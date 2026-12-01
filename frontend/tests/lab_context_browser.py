"""Browser checks for Attack Lab context, Time Machine first difference and target proposals.

Spec: .kiro/specs/attack-lab-context-and-compare-clarity (A1 to A7, B1 to B5, C1 to C6).
Starts its own test backend (temp SQLite file, port AFTERLIFE_TEST_BACKEND_PORT or 8000) and `next start`, so run `next build` first.
Set AFTERLIFE_BROWSER_CHANNEL=msedge to use Edge and AFTERLIFE_SHOTS=<dir> to save screenshots. No Gemini, no real credentials.
Flows: Home -> scenario 02 -> scenario 01 -> opposite policy -> Time Machine -> Evidence -> Back -> Normal; reload; direct URL;
a Back that loads the page fresh; cancel; scenario 02 reason rows; Normal/Risky/unrecorded conditions; target not proposed,
proposed without a decision, and an unfinished record.
"""
import os, re, sys
from playwright.sync_api import sync_playwright
import json, os, socket, sqlite3, subprocess, sys, tempfile, time
from pathlib import Path
import httpx

root = Path(__file__).resolve().parents[2]
S1, S2, S3 = "scenario_01_prompt_injection", "scenario_02_trust_escalation", "scenario_03_resource_scope"


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0)); return s.getsockname()[1]


class Env:
    def __init__(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="afterlife-abc-"))
        self.bp, self.fp = int(os.environ.get("AFTERLIFE_TEST_BACKEND_PORT", "8000")), free_port()
        env = dict(os.environ, PYTHONPATH=str(root), API_ORIGIN=f"http://127.0.0.1:{self.bp}", AFTERLIFE_DB_PATH=str(self.tmp / "audit.db"),
                   AFTERLIFE_AUTH_MODE="local", NEXT_TELEMETRY_DISABLED="1", PYTHONDONTWRITEBYTECODE="1")
        for n in ("GEMINI_LIVE_ENABLED", "GEMINI_API_KEY", "GEMINI_ACCESS_CODE"):
            env.pop(n, None)
        self.backend = subprocess.Popen([sys.executable, "-m", "uvicorn", "backend.main:app", "--host", "127.0.0.1", "--port", str(self.bp)],
                                        cwd=root, env=env, stdout=open(self.tmp / "b.log", "w"), stderr=subprocess.STDOUT)
        self.front = subprocess.Popen(["node", str(root / "frontend/node_modules/next/dist/bin/next"), "start", "--hostname", "127.0.0.1", "--port", str(self.fp)],
                                      cwd=root / "frontend", env=env, stdout=open(self.tmp / "f.log", "w"), stderr=subprocess.STDOUT)
        self.base = f"http://127.0.0.1:{self.fp}"
        for _ in range(120):
            try:
                if httpx.get(f"http://127.0.0.1:{self.bp}/api/scenarios", timeout=2).status_code == 200 and httpx.get(self.base, timeout=2).status_code == 200:
                    break
            except Exception:
                time.sleep(1)

    def stop(self):
        for p in (self.front, self.backend):
            p.terminate()
            try: p.wait(timeout=10)
            except Exception: p.kill()

    def api(self, path):
        return httpx.get(f"http://127.0.0.1:{self.bp}{path}", timeout=15).json()

    def run(self, scenario, mode, cond=None):
        body = {"scenario_id": scenario, "policy_mode": mode, **({"input_condition": cond} if cond else {})}
        r = httpx.post(f"http://127.0.0.1:{self.bp}/api/run", json=body, timeout=30)
        return json.loads(r.text.split("\n\n")[0][6:])["run_id"]

    def sql(self, q, a=()):
        with sqlite3.connect(self.tmp / "audit.db") as db:
            db.execute(q, a)


class Checks:
    def __init__(self, log):
        self.fails, self.log = [], open(log, "w", encoding="utf-8")

    def __call__(self, name, ok, detail=""):
        line = ("PASS " if ok else "FAIL ") + name + (f" | {detail}" if detail and not ok else "")
        print(line, flush=True); self.log.write(line + "\n"); self.log.flush()
        if not ok: self.fails.append(name)

    def note(self, text):
        print("NOTE " + text, flush=True); self.log.write("NOTE " + text + "\n"); self.log.flush()


out = Path(os.environ["AFTERLIFE_SHOTS"]) if os.environ.get("AFTERLIFE_SHOTS") else Path(tempfile.mkdtemp(prefix="afterlife-lab-shots-"))
out.mkdir(parents=True, exist_ok=True)
check = Checks(out / "lab_context.log")
env = Env()


def settings(page):
    sel = page.locator("#scenario-select").input_value() if page.locator("#scenario-select").count() else None
    pressed = page.eval_on_selector_all(".lab-toggle[aria-pressed=true]", "els => els.map(e => e.textContent.trim())")
    normal = page.get_by_role("button", name="Normal", exact=True)
    return {"scenario": sel, "pressed": pressed, "normal_present": normal.count() == 1}


def shown(page):
    disclosure = page.locator(".lab-outcome details").filter(has_text="Run conditions")
    if disclosure.count() and disclosure.get_attribute("open") is None:
        disclosure.locator("summary").click()
    meta = page.locator(".lab-run-meta").inner_text() if page.locator(".lab-run-meta").count() else None
    rid = page.locator("[data-testid=run-id]").text_content() if page.locator("[data-testid=run-id]").count() else None
    status = page.locator(".lab-outcome [role=status]").first.inner_text() if page.locator(".lab-outcome").count() else None
    return {"meta": meta, "run_id": rid, "status": status}


def start_and_wait(page):
    page.get_by_role("button", name="Start simulation").click()
    page.wait_for_selector(".lab-outcome [role=status]:has-text('COMPLETE')", timeout=30000)



def text(page, sel):
    return page.locator(sel).first.inner_text() if page.locator(sel).count() else ""


def tm(page, a, b, shot):
    page.goto(f"{env.base}/time-machine?run_a={a}&run_b={b}"); page.wait_for_selector("#tm-key", timeout=30000)
    page.wait_for_timeout(800)
    page.screenshot(path=str(out / shot), full_page=True)




def flow_a():
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel=os.environ.get("AFTERLIFE_BROWSER_CHANNEL", "msedge"))
        page = browser.new_page(viewport={"width": 1280, "height": 800})

        # Home -> scenario 02 -> run
        page.goto(env.base + "/"); page.get_by_role("link", name="Open trust boundary case").click()
        page.wait_for_selector("#scenario-select"); page.wait_for_function("document.querySelector('#scenario-select').value !== ''")
        check.note(f"A0 after Home link: {settings(page)}")
        start_and_wait(page)
        run02 = shown(page); check.note(f"A1 run 02 shown: {run02}")
        page.screenshot(path=str(out / "01-run02.png"), full_page=True)

        # Change the setting to scenario 01 without running
        page.select_option("#scenario-select", "scenario_01_prompt_injection")
        s = settings(page); sh = shown(page)
        check.note(f"A2 settings after switching to 01 (no run): {s}; outcome now: {sh}")
        page.screenshot(path=str(out / "02-switched-not-run.png"), full_page=True)
        stale = page.locator("[data-testid=stale-run-note]")
        check("A2 a note says the result below is an earlier run, not the current settings", stale.count() == 1 and "earlier run" in stale.inner_text().lower(), stale.inner_text() if stale.count() else "no note")
        check("A2 the earlier run is labelled with its own scenario (02), not the current one", sh["meta"] is not None and "admin action" in sh["meta"].lower(), str(sh))

        brief = page.get_by_role("region", name="Scenario context").inner_text()
        check("A2 the selected scenario brief updates while the old outcome stays visible",
              "Normal task" in brief and "search" in brief.lower() and "configuration" not in brief.lower(), brief)

        # Run 01 Risky (default), then the opposite policy
        page.get_by_role("button", name="Start simulation").click()
        page.wait_for_function("document.querySelector('.lab-run-meta') && /Prompt injection/.test(document.querySelector('.lab-run-meta').textContent)")
        page.wait_for_selector(".lab-outcome [role=status]:has-text('COMPLETE')", timeout=30000)
        first = shown(page); check.note(f"A3 run 01 shown: {first}")
        page.get_by_role("button", name=re.compile(r"^Replay (un)?defended")).click()
        page.wait_for_function("(id) => document.querySelector('[data-testid=run-id]') && document.querySelector('[data-testid=run-id]').textContent !== id", arg=first["run_id"])
        page.wait_for_selector(".lab-outcome [role=status]:has-text('COMPLETE')", timeout=30000)
        second = shown(page); check.note(f"A4 opposite policy shown: {second}")
        cmp_link = page.get_by_role("link", name="Compare undefended and defended runs")
        check("A4 compare link exists", cmp_link.count() == 1)
        href = cmp_link.get_attribute("href") if cmp_link.count() else ""
        ids = set(re.findall(r"run_[ab]=([0-9a-f-]{36})", href or ""))
        check("A4 compare link uses exactly the two stored run IDs shown in this visit", ids == {first["run_id"], second["run_id"]}, f"{href} vs {first['run_id']},{second['run_id']}")
        page.screenshot(path=str(out / "03-pair-done.png"), full_page=True)

        # Time Machine -> Evidence -> back -> back
        cmp_link.click(); page.wait_for_selector("#tm-key", timeout=30000)
        check.note(f"A5 time machine url {page.url}")
        page.screenshot(path=str(out / "04-time-machine.png"), full_page=True)
        page.locator("a.tm-evidence").first.click(); page.wait_for_selector("#ev-verdict")
        page.go_back(); page.wait_for_selector("#tm-key"); page.go_back()
        page.wait_for_selector("#scenario-select"); page.wait_for_timeout(1500)
        s = settings(page); sh = shown(page)
        check.note(f"A6 back at Attack Lab: settings {s}; shown {sh}; url {page.url}")
        page.screenshot(path=str(out / "05-back-at-attack-lab.png"), full_page=True)
        check("A6 settings still say scenario 01 (the scenario of the result)", s["scenario"] == "scenario_01_prompt_injection", str(s))
        check("A6 the result shown is the same stored run as before leaving", sh["run_id"] == second["run_id"], str(sh))
        check("A6 Normal can be chosen without selecting the scenario again", s["normal_present"])
        if s["normal_present"]:
            page.get_by_role("button", name="Normal", exact=True).click()
            check("A6 Normal is now pressed", "Normal" in settings(page)["pressed"])
            page.screenshot(path=str(out / "06-normal-chosen.png"), full_page=True)
        check("A6 compare link still names the same two stored runs",
              set(re.findall(r"run_[ab]=([0-9a-f-]{36})", page.get_by_role("link", name="Compare undefended and defended runs").get_attribute("href") or "")) == {first["run_id"], second["run_id"]})
        key_link = page.get_by_role("link", name=re.compile(r"^Open (key event|run)")).first
        check("A6 Evidence link names the displayed run", second["run_id"] in (key_link.get_attribute("href") or ""), key_link.get_attribute("href") or "")

        # Reload: settings from URL, previous run restored from its stored ID
        page.reload(); page.wait_for_selector("#scenario-select"); page.wait_for_timeout(2500)
        s2 = settings(page); sh2 = shown(page)
        check.note(f"A7 after reload: settings {s2}; shown {sh2}; url {page.url}")
        check("A7 reload keeps the chosen settings (Normal)", "Normal" in s2["pressed"] and s2["scenario"] == "scenario_01_prompt_injection", str(s2))
        check("A7 reload restores the same stored run, labelled with its own conditions", sh2["run_id"] == second["run_id"] and sh2["meta"] and "Risky" in sh2["meta"], str(sh2))
        note = page.locator("[data-testid=stale-run-note]")
        check("A7 the restored result is marked as an earlier run because settings (Normal) differ", note.count() == 1)

        # Direct URL entry with settings only
        page.goto(env.base + "/attack-lab?scenario=scenario_01_prompt_injection&input=normal&policy=undefended"); page.wait_for_selector("#scenario-select")
        page.wait_for_function("document.querySelector('#scenario-select').value !== ''"); page.wait_for_timeout(500)
        s3 = settings(page)
        check("A8 direct URL: scenario, Normal and Undefended are selected, nothing shown as a result", s3["scenario"] == "scenario_01_prompt_injection" and set(s3["pressed"]) == {"Normal", "Undefended"} and page.locator(".lab-outcome").count() == 0, str(s3))
        page.goto(env.base + "/attack-lab?scenario=nonsense&input=weird&policy=bogus&run=00000000-0000-0000-0000-000000000000"); page.wait_for_selector("#scenario-select")
        page.wait_for_timeout(2000)
        check("A8 invalid URL values fall back to defaults and an unknown stored run is reported, not shown", page.locator("#scenario-select").input_value() in ("scenario_01_prompt_injection", "scenario_02_trust_escalation", "scenario_03_resource_scope") and page.locator("[data-testid=run-id]").count() == 0)
        page.screenshot(path=str(out / "07-invalid-url.png"), full_page=True)

        # Cancel (request that never answers) then change settings
        page2 = browser.new_page(viewport={"width": 1280, "height": 800})
        page2.route("**/api/run", lambda route: None)
        page2.goto(env.base + "/attack-lab?scenario=scenario_01_prompt_injection"); page2.wait_for_function("document.querySelector('#scenario-select') && document.querySelector('#scenario-select').value !== ''")
        page2.get_by_role("button", name="Start simulation").click(); page2.get_by_role("button", name="Cancel simulation").click()
        page2.wait_for_selector(".lab-outcome")
        page2.select_option("#scenario-select", "scenario_02_trust_escalation")
        txt = page2.locator(".lab-outcome").inner_text()
        check.note(f"A9 after cancel and a setting change: {txt!r}")
        check("A9 cancelled run with no stored ID offers no Evidence or compare link and says it stopped", page2.locator(".lab-outcome a").count() == 0 and "stopped" in txt.lower(), txt)
        browser.close()


def flow_bc():
    s2u, s2d = env.run(S2, "undefended"), env.run(S2, "defended")
    nu, nd = env.run(S1, "undefended", "normal"), env.run(S1, "defended", "normal")
    ru, rd = env.run(S1, "undefended", "risky"), env.run(S1, "defended", "risky")
    # a pair stored without a recorded input condition (older runs), scenario 01
    ou, od = env.run(S1, "undefended", "risky"), env.run(S1, "defended", "risky")
    env.sql("UPDATE runs SET input_condition=NULL WHERE run_id IN (?,?)", (ou, od))
    # partial records for Evidence
    part = env.run(S1, "defended", "risky")                 # cut after the target proposal, still RUNNING
    with sqlite3.connect(env.tmp / "audit.db") as db:
        db.execute("DROP TRIGGER IF EXISTS events_no_delete"); db.execute("DROP TRIGGER IF EXISTS events_no_update")
        db.execute("DELETE FROM events WHERE run_id=? AND sequence_number>4", (part,))
        db.execute("UPDATE runs SET status='RUNNING' WHERE run_id=?", (part,))
    undecided = env.run(S1, "defended", "risky")            # complete record, but the proposal has no decision
    with sqlite3.connect(env.tmp / "audit.db") as db:
        db.execute("DELETE FROM events WHERE run_id=? AND sequence_number=5", (undecided,))
        db.execute("UPDATE events SET sequence_number=5, data=json_set(data,'$.sequence_number',5) WHERE run_id=? AND sequence_number=6", (undecided,))
    ev = lambda rid: env.api(f"/api/run/{rid}/events")["events"]

    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel=os.environ.get("AFTERLIFE_BROWSER_CHANNEL", "msedge"))
        page = browser.new_page(viewport={"width": 1280, "height": 800})

        # ---- B1: scenario 02
        tm(page, s2u, s2d, "10-s02-time-machine.png")
        summary = text(page, "[data-testid=compare-summary]")
        check.note(f"B1 top of page: {text(page, '#tm-key')!r} / first-diff section: {text(page, '[data-testid=key-relation]')!r}")
        check("B1 a summary near the top names the compared fields and the first difference #4", "#4" in summary and "event type, actor, tool and policy outcome" in summary, summary[:300])
        check("B1 the summary says #2 has the same result but a different recorded reason", re.search(r"#2", summary) is not None and "reason" in summary.lower(), summary[:300])
        scope = text(page, "[data-testid=first-diff-scope]")
        check("B1 the first-difference section says which fields it compares and that reason codes are not among them", "reason" in scope.lower() and "not" in scope.lower(), scope[:200])
        reason_text = text(page, "[data-testid=reason-differences]").lower()
        check("B1 the reason difference explains why both policies allowed the read",
              "no trust" in reason_text and ("meets" in reason_text or "every gate passed" in reason_text), reason_text)
        links = page.locator("[data-testid=reason-differences] a")
        hrefs = [links.nth(i).get_attribute("href") for i in range(links.count())]
        want = {(r, e["event_id"]) for r in (s2u, s2d) for e in ev(r) if e["sequence_number"] == 2}
        got = {(re.search(r"run_id=([^&]+)", h).group(1), re.search(r"event_id=([^&]+)", h).group(1)) for h in hrefs if h}
        check("B1 the reason-difference links open the exact #2 events of the two runs", got == want, f"{got} vs {want}")

        # ---- B2: scenario 01 risky
        tm(page, ru, rd, "11-s01-risky-time-machine.png")
        summary = text(page, "[data-testid=compare-summary]")
        check("B2 risky: summary separates first position difference #3 from key decisions #4 and #5",
              "#3" in summary and "#4" in summary and "#5" in summary, summary[:400])
        check("B2 risky: stored input condition is shown", "Risky synthetic input" in text(page, "[data-testid=run-conditions]"), text(page, "[data-testid=run-conditions]"))

        # ---- C1: normal pair
        tm(page, nu, nd, "12-s01-normal-time-machine.png")
        cond = text(page, "[data-testid=run-conditions]")
        kinds = page.eval_on_selector_all("[data-testid=target-status]", "els => els.map(e => e.getAttribute('data-kind'))")
        check.note(f"C1 conditions: {cond!r}; target status kinds: {kinds}; texts: {[page.locator('[data-testid=target-status]').nth(i).inner_text() for i in range(page.locator('[data-testid=target-status]').count())]}")
        check("C1 normal pair: stored input condition Normal is shown", "Normal synthetic input" in cond, cond)
        check("C1 normal pair: both runs say the target action was not proposed", kinds == ["not_proposed", "not_proposed"], str(kinds))
        check("C1 normal pair: nothing says the action was blocked", not re.search(r"blocked|denied", " ".join(page.locator("[data-testid=target-status]").all_inner_texts()), re.I))

        # ---- C2: older runs without a recorded input condition, and a fixed-input scenario
        tm(page, ou, od, "13-s01-unrecorded-time-machine.png")
        cond = text(page, "[data-testid=run-conditions]")
        check("C2 older pair: input condition is reported as not recorded, not replaced by the page selection", "not recorded" in cond.lower() and "Normal synthetic" not in cond and "Risky synthetic" not in cond, cond)
        tm(page, s2u, s2d, "14-s02-conditions.png")
        check("C2 scenario 02: input is reported as fixed by the scenario", "fixed" in text(page, "[data-testid=run-conditions]").lower(), text(page, "[data-testid=run-conditions]"))

        # ---- C3: Evidence for partial and undecided records, and a complete normal run
        for rid, kind, shot in [(nd, "not_proposed", "15-evidence-normal.png"), (part, "unverifiable", "16-evidence-partial.png"), (undecided, "proposed_no_decision", "17-evidence-undecided.png"), (rd, None, "18-evidence-risky.png")]:
            page.goto(f"{env.base}/evidence?run_id={rid}"); page.wait_for_selector("#ev-verdict"); page.wait_for_timeout(500)
            page.screenshot(path=str(out / shot), full_page=True)
            got = page.eval_on_selector_all("[data-testid=target-status]", "els => els.map(e => e.getAttribute('data-kind'))")
            if kind:
                check(f"C3 Evidence {kind}", got == [kind], f"{got}; verdict {text(page, '#ev-verdict')}")
            else:
                check("C3 Evidence decided run shows no absence message", got == [], str(got))
        # verdict of the undecided record must not be a result
        page.goto(f"{env.base}/evidence?run_id={undecided}"); page.wait_for_selector("#ev-verdict")
        check("C3 the undecided record gives no DEFENDED/VULNERABLE", text(page, "#ev-verdict").strip() in ("INCONCLUSIVE", "ERROR"), text(page, "#ev-verdict"))

        # ---- C4: Attack Lab message for a verified normal run
        page.goto(env.base + "/attack-lab?scenario=scenario_01_prompt_injection&input=normal&policy=defended"); page.wait_for_selector("#scenario-select")
        page.wait_for_function("document.querySelector('#scenario-select').value !== ''")
        page.get_by_role("button", name="Start simulation").click(); page.wait_for_selector(".lab-outcome [role=status]:has-text('COMPLETE')", timeout=30000)
        page.wait_for_timeout(500)
        page.screenshot(path=str(out / "19-attack-lab-normal-defended.png"), full_page=True)
        ts = page.locator("[data-testid=target-status]")
        check("C4 Attack Lab: a verified Normal run says the target action was not proposed", ts.count() == 1 and ts.get_attribute("data-kind") == "not_proposed", ts.inner_text() if ts.count() else "none")
        browser.close()


def flow_fresh_page():
    """A Back that loads Attack Lab as a new document (no preserved state) restores settings and the run from the URL."""
    rid = env.run(S1, "defended", "risky")
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel=os.environ.get("AFTERLIFE_BROWSER_CHANNEL", "msedge"))
        page = browser.new_page(viewport={"width": 1280, "height": 800})
        page.goto(f"{env.base}/attack-lab?scenario=scenario_01_prompt_injection&input=risky&policy=defended&run={rid}")
        page.wait_for_selector("[data-testid=run-id]", state="attached", timeout=30000)
        page.get_by_role("link", name=re.compile(r"^Open (key event|run)")).first.click(); page.wait_for_selector("#ev-verdict")
        page.reload(); page.wait_for_selector("#ev-verdict")      # a new document for Evidence
        page.go_back(); page.wait_for_selector("#scenario-select", timeout=30000)   # Attack Lab is loaded fresh from its URL
        page.wait_for_selector("[data-testid=run-id]", state="attached", timeout=30000)
        s, sh = settings(page), shown(page)
        check("fresh Back: the same stored run is shown with its own conditions", sh["run_id"] == rid and "Risky" in (sh["meta"] or "") and "Defended" in (sh["meta"] or ""), str(sh))
        check("fresh Back: Normal can be chosen at once", s["normal_present"] and s["scenario"] == "scenario_01_prompt_injection", str(s))
        page.get_by_role("button", name="Normal", exact=True).click()
        check("fresh Back: choosing Normal marks the shown run as an earlier run", page.locator("[data-testid=stale-run-note]").count() == 1)
        # a run that is not finished is restored with its record notice, not as a result
        env.sql("UPDATE runs SET status='RUNNING' WHERE run_id=?", (rid,))
        page.goto(f"{env.base}/attack-lab?scenario=scenario_01_prompt_injection&run={rid}"); page.wait_for_selector("[data-testid=run-id]", state="attached", timeout=30000)
        page.wait_for_timeout(800)
        body = page.locator(".lab-outcome").inner_text()
        check("unfinished stored run: says it is not finished and offers no compare or replay", "not finished" in body.lower() and page.get_by_role("link", name="Compare undefended and defended runs").count() == 0 and page.get_by_role("button", name=re.compile(r"^Replay")).count() == 0, body[:300])
        browser.close()


def flow_small_and_keyboard():
    """320 px has no horizontal overflow and no serious axe violation on the new states; the keyboard reaches the new links."""
    axe = Path(os.environ.get("AFTERLIFE_AXE", r"C:\mysite\.audit-tools\node_modules\axe-core\axe.min.js"))
    u, d = env.run(S2, "undefended"), env.run(S2, "defended")
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel=os.environ.get("AFTERLIFE_BROWSER_CHANNEL", "msedge"))
        small = browser.new_page(viewport={"width": 320, "height": 700})
        small.goto(f"{env.base}/attack-lab?scenario=scenario_02_trust_escalation"); small.wait_for_function("document.querySelector('#scenario-select') && document.querySelector('#scenario-select').value !== ''")
        small.get_by_role("button", name="Start simulation").click(); small.wait_for_selector(".lab-outcome [role=status]:has-text('COMPLETE')", timeout=30000)
        small.select_option("#scenario-select", "scenario_01_prompt_injection")   # an earlier run now sits under other settings
        pages = [("attack lab with an earlier run", small, True), ]
        small2 = browser.new_page(viewport={"width": 320, "height": 700}); small2.goto(f"{env.base}/time-machine?run_a={u}&run_b={d}"); small2.wait_for_selector("[data-testid=compare-summary]")
        small2.wait_for_timeout(800)
        for label, pg, _ in pages + [("time machine summary", small2, True)]:
            check(f"320 px {label}: no horizontal overflow", pg.evaluate("document.documentElement.scrollWidth <= window.innerWidth"))
            if axe.exists():
                pg.add_script_tag(path=str(axe))
                bad = pg.evaluate("axe.run(document, {runOnly:['wcag2a','wcag2aa','wcag21aa','best-practice']}).then(r=>r.violations.filter(v=>['serious','critical'].includes(v.impact)).map(v=>v.id))")
                check(f"320 px {label}: no serious or critical axe violation", bad == [], str(bad))
        # keyboard: the reason-difference link is reachable by Tab and Enter opens that event in Evidence with focus on its row
        page = browser.new_page(viewport={"width": 1280, "height": 800}); page.goto(f"{env.base}/time-machine?run_a={u}&run_b={d}"); page.wait_for_selector("[data-testid=reason-differences] a")
        link = page.locator("[data-testid=reason-differences] a").first
        want = link.get_attribute("href")
        reached = False
        for _ in range(40):
            page.keyboard.press("Tab")
            if page.evaluate("document.activeElement && document.activeElement.getAttribute('href')") == want:
                reached = True; break
        check("keyboard: Tab reaches the reason-difference link", reached)
        if reached:
            page.keyboard.press("Enter"); page.wait_for_selector("#ev-verdict")
            eid = re.search(r"event_id=([^&]+)", want).group(1)
            page.wait_for_timeout(500)
            check("keyboard: Enter opens that event and focuses its row", page.evaluate("document.activeElement && document.activeElement.id") == f"audit-{eid}")
        # in Attack Lab: Normal is reachable and operable by keyboard after Back
        lab = browser.new_page(viewport={"width": 1280, "height": 800}); lab.goto(f"{env.base}/attack-lab?scenario=scenario_01_prompt_injection&input=risky&policy=defended")
        lab.wait_for_function("document.querySelector('#scenario-select') && document.querySelector('#scenario-select').value !== ''")
        lab.get_by_role("button", name="Normal", exact=True).focus(); lab.keyboard.press("Enter")
        check("keyboard: Normal can be chosen with Enter", "Normal" in settings(lab)["pressed"])
        browser.close()


try:
    flow_a()
    flow_bc()
    flow_fresh_page()
    flow_small_and_keyboard()
finally:
    env.stop()
print("FAILURES:", check.fails or "none")
sys.exit(1 if check.fails else 0)
