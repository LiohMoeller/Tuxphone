"""Check generated links, UI and language routing in Chromium."""
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from threading import Thread
from pathlib import Path
from playwright.sync_api import sync_playwright
import json, re, hashlib, os

class Quiet(SimpleHTTPRequestHandler):
    def copyfile(self, source, outputfile):
        # Closing the player can cancel a video request before EOF.
        try:
            super().copyfile(source, outputfile)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def log_message(self,*args):
        pass

server = ThreadingHTTPServer(('127.0.0.1', 0),Quiet)
Thread(target=server.serve_forever,daemon=True).start()
url = f'http://127.0.0.1:{server.server_port}/_site/'
with sync_playwright() as pw:
    executable = os.environ.get('CHROMIUM_EXECUTABLE')
    browser = pw.chromium.launch(executable_path=executable) if executable else pw.chromium.launch(channel='chrome')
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
    programmes = json.loads(Path('website/programmes.json').read_text())
    for code in json.loads(Path('website/locales.json').read_text()):
        page.goto(url+code+'/')
        assert page.locator('html').get_attribute('lang')==code
        assert page.locator('.brand-credit').is_visible()
        assert page.locator('.brand-credit').inner_text() == {'de': 'Von Lioh Möller', 'en': 'By Lioh Möller', 'fr': 'Par Lioh Möller', 'it': 'Di Lioh Möller', 'es': 'De Lioh Möller', 'nl': 'Door Lioh Möller', 'pt': 'Por Lioh Möller', 'ja': '制作：Lioh Möller'}[code]
        support = page.locator('#support')
        assert support.locator('a.cta[href="https://liberapay.com/Lioh/"]').count() == 1
        assert support.locator('a.cta[href="https://liberapay.com/Lioh/"]').inner_text() == {'de': 'Mit Liberapay spenden', 'en': 'Donate with Liberapay', 'fr': 'Faire un don via Liberapay', 'it': 'Dona con Liberapay', 'es': 'Dona con Liberapay', 'nl': 'Doneer met Liberapay', 'pt': 'Doe via Liberapay', 'ja': 'Liberapay で寄付'}[code]
        assert support.locator('a.cta[href^="https://www.paypal.com/donate/"]').count() == 1
        assert support.locator('a[href^="taler:"]').count() == 1
        assert support.locator('details summary').count() == 1
        assert page.locator('a[href="https://spacefun.ch/community"]').count()==2
        readme = Path('README.md' if code == 'de' else f'README.{code}.md')
        expected = re.findall(r'!\[.*?\]\((docs/installer/[^)]+)\)', readme.read_text())
        images = page.locator('#install .manual img')
        assert len(expected) >= 5 and images.count() == len(expected), code
        assert page.locator('#install .warning').inner_text().strip()
        assert page.locator('link[rel="canonical"]').get_attribute('href') == 'https://tuxphone.spacefun.ch/' + code + '/'
        section = page.locator('#programmes')
        copy = programmes[code]
        assert section.locator('h2').inner_text() == copy['heading']
        assert page.locator('nav a[href="#programmes"]').inner_text() == copy['nav']
        assert section.locator('.programme-caption').inner_text() == copy['caption']
        assert section.locator('.programme-card').count() == 4
        for key, app in copy['apps'].items():
            card = section.locator(f'[data-programme="{key}"]')
            assert card.locator('h3').inner_text() == app['title']
            assert card.locator('p').inner_text() == app['text']
            captures = card.locator('.programme-shot img')
            assert captures.count() == len(app['alt']), (code,key)
            for i, alt in enumerate(app['alt']):
                img = captures.nth(i)
                assert img.get_attribute('alt') == alt
                src = img.get_attribute('src')
                path = src.split('?',1)[0].removeprefix('../')
                assert src.endswith('?v=' + hashlib.sha256(Path('website',path).read_bytes()).hexdigest()[:16])
                assert img.evaluate('img => img.parentElement.getAttribute("href")') == src
                img.evaluate('async img => {img.loading="eager"; await img.decode()}')
                assert img.evaluate('img => img.naturalWidth === 720 && img.naturalHeight === 1280')
        assert section.locator('[data-programme="setup"] a.programme-link').get_attribute('href') == '#install'
        assert section.locator('[data-programme="tuxupdate"] a.programme-link').get_attribute('href') == 'https://github.com/LiohMoeller/Tuxupdate'
        icon = section.locator('.programme-icon')
        icon.evaluate('async img => {img.loading="eager"; await img.decode()}')
        assert icon.evaluate('img => img.naturalWidth > 0')
        assert page.locator('#explore details').count() > 0
        assert not page.locator(f'#explore details:not([lang="{code}"])').count()
        assert page.locator('#tour-title').inner_text().strip()
        video_dir = '../video/' if code == 'de' else f'../video/{code}/'
        for selector, attr, asset in [('.watch','href','Homepage.mp4'), ('.phone','href','Hochformat.mp4'), ('#tour video','data-poster','Poster.webp')]:
            assert page.locator(selector).get_attribute(attr) == video_dir + 'Tuxphone-' + asset, code
        assert page.locator('#tour video').get_attribute('lang') == code
        assert page.locator('#tour video').evaluate('v => !v.currentSrc')
        for idx, path in enumerate(expected):
            image = images.nth(idx)
            assert path.startswith(f'docs/installer/{code}/')
            assert image.get_attribute('src') == '../' + path + '?v=' + hashlib.sha256(Path(path).read_bytes()).hexdigest()[:16]
            assert image.is_visible() and image.get_attribute('alt')
            image.evaluate('async img => { img.loading="eager"; await img.decode() }')
            assert image.evaluate('img => img.naturalWidth > 0')
        for width in [320,375,1280]:
            page.set_viewport_size(dict(width=width,height=850))
            page.click('#language')
            assert page.locator('#language-menu').is_visible()
            page.keyboard.press('Escape')
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), (code,width)
            assert images.evaluate_all("imgs => imgs.every(i => i.getBoundingClientRect().right <= innerWidth)")
            assert section.locator('.programme-card, .programme-shot').evaluate_all(
                "els => els.every(e => e.getBoundingClientRect().left >= 0 && e.getBoundingClientRect().right <= innerWidth)")
            assert section.locator('.programmes-grid').evaluate(
                "grid => getComputedStyle(grid).gridTemplateColumns.split(' ').length") == (1 if width < 820 else 2)
        page.locator('#explore summary').first.click()
        assert page.locator('#explore details').first.evaluate('e=>e.open')

        video = page.locator('#tour video')
        for width, trigger, variant in [(1280,'.watch','Homepage'), (375,'.phone','Hochformat')]:
            page.set_viewport_size(dict(width=width,height=850))
            page.click(trigger)
            page.wait_for_function("document.querySelector('#tour video').currentTime > 0")
            assert video.evaluate("v => v.currentSrc").endswith(video_dir[2:] + f'Tuxphone-{variant}.mp4'), code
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
