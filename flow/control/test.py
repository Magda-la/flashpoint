"""Offline browser acceptance test. No report fixtures or downloads retained."""
import json
import os
from pathlib import Path
from playwright.sync_api import sync_playwright, expect


def main():
    html = Path(__file__).resolve().with_name('index.html')
    assert html.is_file(), 'Missing Mission Control viewer'
    root = dict(id='source', stage='read', variant='alpha', item='test', kind='task',
                status='cached', decision='pass', parents=[], elapsed_ms=15, tokens=42,
                cost_usd=0.003, input_hash='abc', hash='xyz', model='local', citations=[])
    child = dict(root, id='review', stage='check', status='held', parents=['source'],
                 citations=['source', 'external'], cost_usd=None, extra='<img src=x>')
    report = dict(run='current', manifest='demo', elapsed_ms=88, records=[child, root])
    baseline = dict(report, run='previous', elapsed_ms=90, records=[
        dict(child, status='ok'), dict(root, id='gone')])
    with sync_playwright() as p:
        channel = 'msedge' if Path('/Applications/Microsoft Edge.app').exists() else None
        browser = p.chromium.launch(channel=os.getenv('FLOW_BROWSER', channel))
        page = browser.new_page(offline=True)
        page.set_default_timeout(3500)
        errors = []
        page.on('pageerror', lambda e: errors.append(str(e)))
        page.on('request', lambda r: errors.append(r.url) if r.url.startswith('http') else None)
        page.goto(html.as_uri())
        loc = page.locator

        def load(data, target='#file'):
            page.set_input_files(target, dict(name='test.json', mimeType='application/json',
                                             buffer=json.dumps(data).encode()))

        load(report)
        expect(loc('tbody tr')).to_have_count(2)
        expect(loc('#metrics')).to_contain_text('1 unknown')
        expect(loc('#metrics')).to_contain_text('84')
        expect(loc('#graph .node')).to_have_count(2)
        expect(loc('#graph .edge')).to_have_count(1)
        loc('#graph .node').filter(has_text='review').click()
        expect(loc('dialog')).to_contain_text(child['extra'])
        assert not loc('img').count()
        loc('dialog button').filter(has_text='source').first.click()
        expect(loc('dialog h2')).to_have_text('source')
        page.keyboard.press('Escape')
        load(baseline, '#baseline')
        for term in ('Changed', 'Added', 'Removed'):
            expect(loc('tbody')).to_contain_text(term)
        loc('#status').select_option('held')
        expect(loc('tbody tr')).to_have_count(1)
        with page.expect_download() as event:
            loc('#export').click()
        assert json.loads(event.value.path().read_text())['records'] == [child]
        loc('#reset').click()
        loc('#query').fill('gone')
        expect(loc('tbody tr')).to_have_count(1)
        loc('#reset').click()
        for width in (1280, 390):
            page.set_viewport_size(dict(width=width, height=820))
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
        load(dict(report, records=[root, root]))
        expect(loc('#error')).to_contain_text('Duplicate')
        expect(loc('tbody tr')).to_have_count(3)
        load(dict(report, records=[dict(root, parents=['source', 'missing'])]))
        expect(loc('#warning')).to_contain_text('cycle')
        expect(loc('#warning')).to_contain_text('missing')
        load(dict(report, records=[]))
        expect(loc('tbody tr')).to_have_count(0)
        assert not errors, errors
        print('PASS: offline browser', browser.version, 'load, graph, drilldown, comparison, filters, JSON download, mobile, validation')
        browser.close()


if __name__ == '__main__':
    main()
