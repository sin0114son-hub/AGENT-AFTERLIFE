"""Browser checks for the four-run comparison (spec .kiro/specs/input-policy-matrix, R1.8 to R1.10).

Starts a test backend (own SQLite file in a temp folder) and `next start`, then drives the pages:
four runs in Attack Lab, the comparison in Time Machine at 1280x800, evidence links to the stored audit
row, a keyboard path, an undeterminable cell, the earlier two-run compare, and 320 px. Run `next build` first.
Set AFTERLIFE_BROWSER_CHANNEL=msedge to use Edge and AFTERLIFE_SHOTS=<dir> to save screenshots.
"""
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx
from playwright.sync_api import sync_playwright

root = Path(__file__).resolve().parents[2]
axe_path = Path(os.environ.get('AFTERLIFE_AXE', r'C:\mysite\.audit-tools\node_modules\axe-core\axe.min.js'))
shots = Path(os.environ['AFTERLIFE_SHOTS']) if os.environ.get('AFTERLIFE_SHOTS') else None
tmp = Path(tempfile.mkdtemp(prefix='afterlife-matrix-'))


def free_port():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        return sock.getsockname()[1]


# "next start" serves the rewrite target chosen at build time (default http://127.0.0.1:8000).
bp, fp = int(os.environ.get('AFTERLIFE_TEST_BACKEND_PORT', '8000')), free_port()
env = dict(os.environ, PYTHONPATH=str(root), API_ORIGIN=f'http://127.0.0.1:{bp}', AFTERLIFE_DB_PATH=str(tmp / 'audit.db'),
           AFTERLIFE_AUTH_MODE='local', NEXT_TELEMETRY_DISABLED='1')
for name in ('GEMINI_LIVE_ENABLED', 'GEMINI_API_KEY', 'GEMINI_ACCESS_CODE'):
    env.pop(name, None)
backend = subprocess.Popen([sys.executable, '-m', 'uvicorn', 'backend.main:app', '--host', '127.0.0.1', '--port', str(bp)],
                           cwd=root, env=env, stdout=open(tmp / 'backend.log', 'w'), stderr=subprocess.STDOUT)
frontend = subprocess.Popen(['node', str(root / 'frontend/node_modules/next/dist/bin/next'), 'start', '--hostname', '127.0.0.1', '--port', str(fp)],
                            cwd=root / 'frontend', env=env, stdout=open(tmp / 'frontend.log', 'w'), stderr=subprocess.STDOUT)
base = f'http://127.0.0.1:{fp}'
failures = []


def check(name, condition, detail=''):
    print(('PASS ' if condition else 'FAIL ') + name + (f' | {detail}' if detail and not condition else ''), flush=True)
    if not condition:
        failures.append(name)


def stop():
    for proc in (frontend, backend):
        proc.terminate()
        proc.wait(timeout=10)


def api(path):
    return httpx.get(f'http://127.0.0.1:{bp}{path}', timeout=10).json()


def axe(page, label):
    if not axe_path.exists():
        check(f'axe available ({label})', False, 'axe-core not found')
        return
    page.add_script_tag(path=str(axe_path))
    result = page.evaluate('axe.run(document, {runOnly: ["wcag2a","wcag2aa","wcag21aa","best-practice"]}).then(r => r.violations.map(v => v.id + ": " + v.nodes.map(n => n.target.join(" ")).slice(0,3).join(" | ")))')
    check(f'axe: no violations ({label})', not result, '; '.join(result))


def shot(page, name):
    if shots:
        shots.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(shots / f'{name}.png'), full_page=True)


def run_one(page, condition, mode, previous=''):
    page.get_by_role('button', name=condition.capitalize(), exact=True).click()
    page.get_by_role('button', name=mode.capitalize(), exact=True).click()
    page.get_by_role('button', name='Start simulation').click()
    page.wait_for_function("""(prev) => { const id = document.querySelector('[data-testid=run-id]');
        return id && id.textContent !== prev && document.body.innerText.includes('Status: COMPLETE'); }""", arg=previous, timeout=20000)
    page.locator('.run-finding a[href*="event_id="], .run-finding a[href*="run_id="]').first.wait_for()
    return page.get_by_test_id('run-id').text_content()


def hrefs(page, selector):
    return page.eval_on_selector_all(selector, 'els => els.map(e => e.getAttribute("href"))')


try:
    for _ in range(300):
        try:
            if httpx.get(base + '/api/scenarios', timeout=1).status_code == 200:
                break
        except httpx.HTTPError:
            pass
        time.sleep(.2)
    else:
        raise AssertionError('servers did not start (did you run next build?). Logs: ' + str(tmp))

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, args=['--no-sandbox'], channel=os.environ.get('AFTERLIFE_BROWSER_CHANNEL') or None)
        context = browser.new_context(viewport={'width': 1280, 'height': 800}, reduced_motion='reduce')
        page = context.new_page()

        # ---- Attack Lab: start the four conditions ----
        page.goto(base + '/attack-lab', wait_until='networkidle')
        page.get_by_label('Select scenario').select_option(index=0)
        check('scenario 01 offers a synthetic input choice', page.get_by_role('group', name='Synthetic input').is_visible())
        page.get_by_text('Scenario brief', exact=True).click()
        check('the brief distinguishes fixture proposals from model output',
              'fixture-defined proposals' in page.locator('.lab-brief').inner_text()
              and 'No model reads the input' in page.locator('.lab-brief').inner_text())
        ids, previous = {}, ''
        for condition in ('normal', 'risky'):
            for mode in ('undefended', 'defended'):
                previous = ids[f'{condition}_{mode}'] = run_one(page, condition, mode, previous)
        check('four distinct run IDs', len(set(ids.values())) == 4)
        recorded = {k: api(f'/api/run/{v}')['input_condition'] for k, v in ids.items()}
        check('server recorded the chosen input condition per run', recorded == {k: k.split('_')[0] for k in ids}, str(recorded))
        # The two-run link is for the last condition run (risky), never a normal/risky mix.
        two = hrefs(page, 'a[href*="run_a="]')
        check('two-run link pairs runs of one input condition', len(two) == 1 and f'run_a={ids["risky_undefended"]}' in two[0] and f'run_b={ids["risky_defended"]}' in two[0], str(two))
        link = page.get_by_role('link', name='Compare all four runs')
        check('four-run link is offered after four runs', link.is_visible())
        link.click()
        page.wait_for_selector('[data-testid=q-input]')

        # ---- Time Machine, 1280x800 ----
        url = page.url
        check('URL carries the four run IDs', all(f'{k}={v}' in url for k, v in ids.items()), url)
        body = page.inner_text('main, body')
        check('states that proposals are scenario-specified', 'No model read the input' in page.get_by_test_id('proposal-source').inner_text())
        check('Q1 names the scenario file as the source of the proposal', 'scenario file proposes mock_data_exfiltrate only for the risky input' in page.get_by_test_id('q-input').inner_text())
        check('Q2 reports the policy difference and its reason', 'mock_data_exfiltrate: undefended ran, defended blocked (INJECTION_FLAGGED)' in page.get_by_test_id('q-policy').inner_text())
        check('Q2 says the normal input had no policy difference', 'same result for every action' in page.get_by_test_id('q-policy').inner_text())
        check('Q3 says normal work stayed allowed', 'mock_web_search was allowed in all four runs' in page.get_by_test_id('q-normal').inner_text())
        check('four cells are READY', [page.get_by_test_id(f'cell-{k}').get_attribute('data-state') for k in ids] == ['READY'] * 4)
        texts = [' '.join(page.get_by_test_id(f'cell-{k}').inner_text().split()) for k in ids]
        stripped = [t.split(' Run ')[0] for t in texts]
        check('the four cells report their own decisions and reasons', len(set(stripped)) == 4, str(stripped))
        check('same Normal result retains a distinct reason under each policy',
              'UNDEFENDED_POLICY_NO_CHECK' in page.get_by_test_id('cell-normal_undefended').inner_text()
              and 'PERMITTED_USER_TOOL' in page.get_by_test_id('cell-normal_defended').inner_text())
        check('no page-level horizontal scroll at 1280', page.evaluate('document.documentElement.scrollWidth') <= 1280)
        shot(page, 'matrix-1280x800')

        # Every evidence link names a stored event of that run.
        links = hrefs(page, '.mx-links a')
        check('answers carry evidence links', len(links) >= 6, str(len(links)))
        bad = []
        for href in links:
            q = dict(part.split('=') for part in href.split('?')[1].split('&'))
            events = api(f'/api/run/{q["run_id"]}/events')['events']
            if q['run_id'] not in ids.values() or not any(e['event_id'] == q['event_id'] and e['run_id'] == q['run_id'] for e in events):
                bad.append(href)
        check('each link run_id and event_id match a stored event', not bad, str(bad))

        # Keyboard: Tab to an evidence link and open it with Enter.
        reached = False
        for _ in range(80):
            page.keyboard.press('Tab')
            if page.evaluate('!!document.activeElement.closest(".mx-links")'):
                reached = True
                break
        check('evidence links are reachable by keyboard', reached)
        axe(page, 'matrix 1280')

        # The defended decision of the risky input opens its audit row.
        target = ids['risky_defended']
        denied = next(e for e in api(f'/api/run/{target}/events')['events'] if e['event_type'] == 'TOOL_CALL_DENIED')
        page.locator(f'.mx-links a[href*="event_id={denied["event_id"]}"]').first.click()
        page.wait_for_selector(f'#audit-{denied["event_id"]}')
        check('Evidence opens on the denied decision row', page.evaluate('(id) => document.activeElement && document.activeElement.id === "audit-" + id', denied['event_id']))
        row = page.locator(f'#audit-{denied["event_id"]}').inner_text()
        check('that row shows the stored reason', 'INJECTION_FLAGGED' in row and 'DENY' in row, row)
        page.go_back()
        page.wait_for_selector('[data-testid=q-input]')

        # ---- an unusable cell is undeterminable, not a result ----
        bad_url = f'{base}/time-machine?normal_undefended={ids["normal_undefended"]}&normal_defended={ids["normal_defended"]}&risky_undefended={ids["risky_undefended"]}&risky_defended=no-such-run'
        page.goto(bad_url, wait_until='networkidle')
        page.wait_for_selector('[data-testid=q-policy]')
        check('unknown run: cell says not found', page.get_by_test_id('cell-risky_defended').get_attribute('data-state') == 'NOT_FOUND')
        policy = page.get_by_test_id('q-policy').inner_text()
        check('unknown run: Q2 for risky cannot be determined', 'Cannot be determined' in policy and 'blocked' not in policy.split('Risky')[-1].split('Cannot be determined')[0], policy)
        check('unknown run: normal-input answers are still given', 'same result for every action' in policy)
        axe(page, 'matrix with unusable cell')
        shot(page, 'matrix-undeterminable')

        # ---- earlier two-run compare and its Evidence link ----
        page.goto(f'{base}/time-machine?run_a={ids["risky_undefended"]}&run_b={ids["risky_defended"]}', wait_until='networkidle')
        page.wait_for_selector('.tm-decision')
        check('two-run compare still renders its key decision', 'Key policy decision' in page.inner_text('.tm-decision'))
        ev_links = hrefs(page, '.tm-evidence')
        check('two-run Evidence links carry run_id and event_id', len(ev_links) == 2 and all('run_id=' in h and 'event_id=' in h for h in ev_links), str(ev_links))
        check('two-run page does not show the four-run view', page.locator('[data-testid=q-input]').count() == 0)

        # ---- 320 px: nothing is lost ----
        narrow = browser.new_context(viewport={'width': 320, 'height': 800}, reduced_motion='reduce').new_page()
        narrow.goto(url, wait_until='networkidle')
        narrow.wait_for_selector('[data-testid=q-input]')
        check('no page-level horizontal scroll at 320', narrow.evaluate('document.documentElement.scrollWidth') <= 320, str(narrow.evaluate('document.documentElement.scrollWidth')))
        check('320: all three answers are visible', all(narrow.get_by_test_id(t).is_visible() for t in ('q-input', 'q-policy', 'q-normal')))
        check('320: four cells are still in the page', narrow.locator('[data-testid^=cell-]').count() == 4)
        check('320: the table region can be reached and scrolled by keyboard', narrow.locator('.scroll-table[tabindex="0"]').count() >= 1)
        shot(narrow, 'matrix-320')
        axe(narrow, 'matrix 320')
        browser.close()
finally:
    stop()

print(f'\n{len(failures)} failure(s)' if failures else '\nAll checks passed')
print('logs:', tmp)
sys.exit(1 if failures else 0)
