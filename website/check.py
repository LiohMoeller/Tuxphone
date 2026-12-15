"""Check generated links, UI and language routing in Chromium."""
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from threading import Thread
from pathlib import Path
from playwright.sync_api import sync_playwright
import json

class Quiet(SimpleHTTPRequestHandler):
    def log_message(self,*args):
        pass

server = ThreadingHTTPServer(('127.0.0.1', 0),Quiet)
Thread(target=server.serve_forever,daemon=True).start()
url = f'http://127.0.0.1:{server.server_port}/_site/'
with sync_playwright() as pw:
    browser = pw.chromium.launch(channel='chrome')
    page = browser.new_page(locale='de-CH')
    errors = []
    page.on('pageerror',lambda e: errors.append(str(e)))
    page.on('response',lambda r: errors.append(r.url) if r.status>=400 else None)
    page.goto(url)
    page.wait_for_url(url+'de/')
    page.click('#language')
    page.locator('button[lang="fr"]').click()
    page.wait_for_url(url+'fr/')
    page.goto(url)
    page.wait_for_url(url+'fr/')
    page.goto(url+'de-AT/?test=1#devices')
    page.wait_for_url(url+'de/?test=1#devices')
    assert page.locator('#language-menu button').count()==8
    for code in json.loads(Path('website/locales.json').read_text()):
        page.goto(url+code+'/')
        assert page.locator('html').get_attribute('lang')==code
        assert page.locator('a[href="https://spacefun.ch/community"]').count()==2
        for width in [375,1280]:
            page.set_viewport_size(dict(width=width,height=850))
            page.click('#language')
            assert page.locator('#language-menu').is_visible()
            page.keyboard.press('Escape')
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), (code,width)
        page.locator('#install summary').first.click()
        assert page.locator('#install details').first.evaluate('e=>e.open')
    assert not errors,errors
    browser.close()
server.shutdown()
