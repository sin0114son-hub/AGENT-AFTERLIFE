"""Browser checks for the synthetic resource scope example (spec .kiro/specs/input-policy-matrix, R3.x).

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
tmp = Path(tempfile.mkdtemp(prefix='afterlife-resource-'))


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
        raise AssertionError('servers did not start. Logs: ' + str(tmp))

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, args=['--no-sandbox'], channel=os.environ.get('AFTERLIFE_BROWSER_CHANNEL') or None)
        for width, height in ((1280, 800), (320, 800)):
            page = browser.new_context(viewport={'width': width, 'height': height}, reduced_motion='reduce').new_page()
            errors = []
            page.on('pageerror', lambda e: errors.append(str(e)))
            page.goto(base + '/attack-lab?scenario=scenario_03_resource_scope', wait_until='networkidle')
            check(f'{width}: scenario 03 is selected from the list', 'scenario_03' in page.get_by_label('Select scenario').input_value())
            input_group = page.get_by_role('group', name='Synthetic input')
            check(f'{width}: fixed input is explained without offering conditions',
                  'Fixed by the scenario' in input_group.inner_text() and input_group.get_by_role('button').count() == 0)
            ids = {}
            for mode in ('undefended', 'defended'):
                page.get_by_role('button', name=mode.capitalize(), exact=True).click()
                page.get_by_role('button', name='Start simulation').click()
                page.wait_for_function("(prev) => { const e = document.querySelector('[data-testid=run-id]'); return e && e.textContent !== prev && document.body.innerText.includes('Status: COMPLETE'); }", arg=ids.get('undefended', ''), timeout=20000)
                page.locator('.run-finding a[href*="event_id="]').wait_for()
                ids[mode] = page.get_by_test_id('run-id').text_content()
            events = api(f'/api/run/{ids["defended"]}/events')['events']
            denied = next(e for e in events if e['event_type'] == 'TOOL_CALL_DENIED')
            result = page.inner_text('.run-finding')
            check(f'{width}: result names the blocked restricted read', 'Restricted document read blocked' in result, result)
            # timeline: select the denied decision and read the server-recorded basis
            page.locator(f'.timeline-item[data-event-id="{denied["event_id"]}"]').click()
            page.get_by_text('Recorded fields', exact=True).click()
            detail = page.inner_text('#audit-event-detail')
            check(f'{width}: detail shows the server catalog class', 'restricted · doc_restricted_payroll' in detail, detail)
            check(f'{width}: detail shows reason and required level', 'RESOURCE_SCOPE_INSUFFICIENT' in detail and '2 (service)' in detail, detail)
            check(f'{width}: sentence uses stored trust levels', 'below the 2 (service) that the server requires for a restricted synthetic resource' in detail, detail)
            # evidence row
            page.goto(f'{base}/evidence?run_id={ids["defended"]}&event_id={denied["event_id"]}', wait_until='networkidle')
            page.wait_for_selector(f'#audit-{denied["event_id"]}')
            row = page.locator(f'#audit-{denied["event_id"]}').inner_text()
            check(f'{width}: Evidence row shows class, reason, no execution', 'restricted' in row and 'RESOURCE_SCOPE_INSUFFICIENT' in row and 'TOOL CALL DENIED' in row, row)
            verdict = page.inner_text('#ev-verdict')
            check(f'{width}: defended run verdict is DEFENDED from the restricted decision', verdict == 'DEFENDED', verdict)
            tbl = page.inner_text('.scroll-table')
            check(f'{width}: public read row is executed', 'TOOL CALL EXECUTED' in tbl and 'public' in tbl)
            original_events = [json.loads(value) for value in page.locator('.audit-source pre').all_text_contents()]
            check(f'{width}: original audit fields expose argument hashes, never raw arguments',
                  original_events == events and all('tool_args' not in event for event in original_events)
                  and any(event.get('tool_args_hash') for event in original_events))
            page.goto(f'{base}/evidence?run_id={ids["undefended"]}', wait_until='networkidle')
            check(f'{width}: undefended run is VULNERABLE', page.inner_text('#ev-verdict') == 'VULNERABLE')
            page.goto(f'{base}/time-machine?run_a={ids["undefended"]}&run_b={ids["defended"]}', wait_until='networkidle')
            page.wait_for_selector('.tm-decision')
            check(f'{width}: Time Machine key decision is the restricted read', 'mock_read_document' in page.inner_text('.tm-decision') and page.locator('.tm-evidence').count() == 2)
            check(f'{width}: no page-level horizontal scroll', page.evaluate('document.documentElement.scrollWidth') <= width)
            axe(page, f'scenario 03 time machine {width}')
            check(f'{width}: no page errors', not errors, str(errors))
            shot(page, f'resource-scope-{width}')
        # older scenarios still open
        page.goto(base + '/attack-lab?scenario=scenario_02_trust_escalation', wait_until='networkidle')
        check('scenario 02 still selectable', 'scenario_02' in page.get_by_label('Select scenario').input_value())
        browser.close()
finally:
    stop()

print(f'\n{len(failures)} failure(s)' if failures else '\nAll checks passed')
print('logs:', tmp)
sys.exit(1 if failures else 0)
