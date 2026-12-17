"""Check generated links, UI and language routing in Chromium."""
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from threading import Thread
from pathlib import Path
from playwright.sync_api import sync_playwright
import json, re, hashlib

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
        readme = Path('README.md' if code == 'de' else f'README.{code}.md')
        expected = re.findall(r'!\[.*?\]\((docs/installer/[^)]+)\)', readme.read_text())
        images = page.locator('#install .manual img')
        assert len(expected) >= 5 and images.count() == len(expected), code
        assert page.locator('#install .warning').inner_text().strip()
        assert page.locator('link[rel="canonical"]').get_attribute('href') == 'https://tuxphone.spacefun.ch/' + code + '/'
        assert page.locator('#explore details').count() > 0
        assert not page.locator(f'#explore details:not([lang="{code}"])').count()
        assert page.locator('#tour-title').inner_text().strip()
        assert page.locator('#tour video').evaluate('v => !v.currentSrc')
        for idx, path in enumerate(expected):
            image = images.nth(idx)
            assert path.startswith(f'docs/installer/{code}/')
            assert image.get_attribute('src') == '../' + path + '?v=' + hashlib.sha256(Path(path).read_bytes()).hexdigest()[:16]
            assert image.is_visible() and image.get_attribute('alt')
            image.evaluate('async img => { img.loading="eager"; await img.decode() }')
            assert image.evaluate('img => img.naturalWidth > 0')
        for width in [375,1280]:
            page.set_viewport_size(dict(width=width,height=850))
            page.click('#language')
            assert page.locator('#language-menu').is_visible()
            page.keyboard.press('Escape')
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), (code,width)
            assert images.evaluate_all("imgs => imgs.every(i => i.getBoundingClientRect().right <= innerWidth)")
        page.locator('#explore summary').first.click()
        assert page.locator('#explore details').first.evaluate('e=>e.open')
    page.goto(url+'de/')
    video = page.locator('#tour video')
    for width, trigger, variant in [(1280,'.watch','Homepage'), (375,'.phone','Hochformat')]:
        page.set_viewport_size(dict(width=width,height=850))
        page.click(trigger)
        page.wait_for_function("document.querySelector('#tour video').currentTime > 0")
        assert video.evaluate("v => v.currentSrc").endswith(f'/video/Tuxphone-{variant}.mp4')
        assert video.evaluate("v => v.videoWidth > v.videoHeight") == (width == 1280)
        bounds = video.bounding_box()
        assert bounds['width'] <= width and bounds['y'] + bounds['height'] <= 850
        if width == 1280:
            page.keyboard.press('Escape')
        else:
            page.click('#tour button')
        page.wait_for_function("document.querySelector('#tour video').paused")
        assert not page.locator('#tour').is_visible()
    assert not errors,errors
    browser.close()
server.shutdown()
