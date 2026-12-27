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
    mobile_page = browser.new_page(locale='de-CH', has_touch=True, is_mobile=True,
                                   viewport={'width':390, 'height':844})
    errors = []
    page.on('pageerror',lambda e: errors.append(str(e)))
    page.on('response',lambda r: errors.append(r.url) if r.status>=400 else None)
    mobile_page.on('pageerror',lambda e: errors.append(str(e)))
    mobile_page.on('response',lambda r: errors.append(r.url) if r.status>=400 else None)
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
    hero = json.loads(Path('website/hero.json').read_text())
    metadata = {row.split('|')[0]: row.split('|')[1:4] for row in Path('website/text.tsv').read_text().splitlines()}
    programmes = json.loads(Path('website/programmes.json').read_text())
    kde_connect = json.loads(Path('website/kde-connect.json').read_text())
    viewer_titles = {'de':'Screenshot ansehen', 'en':'View screenshot', 'fr':'Voir la capture d’écran',
                     'it':'Visualizza screenshot', 'es':'Ver captura de pantalla', 'nl':'Schermafbeelding bekijken',
                     'pt':'Ver captura de tela', 'ja':'スクリーンショットを見る'}
    close_labels = {row.split('|')[0]:row.split('|')[-1] for row in Path('website/text.tsv').read_text().splitlines()}

    def check_anchor(test_page, code):
        test_page.goto(url + code + '/#programmes')
        assert test_page.locator('#programmes').count() == 1
        assert test_page.locator('#programmes').evaluate('old => old.parentElement.id === "apps"')
        test_page.wait_for_function('Math.abs(document.querySelector("#apps").getBoundingClientRect().top - 24) <= 2')
        legacy_top = test_page.locator('#apps').evaluate('section => section.getBoundingClientRect().top')
        test_page.goto(url + code + '/#apps')
        test_page.wait_for_function('Math.abs(document.querySelector("#apps").getBoundingClientRect().top - 24) <= 2')
        assert abs(test_page.locator('#apps').evaluate('section => section.getBoundingClientRect().top') - legacy_top) <= 2

    def exercise_viewer(test_page, code, selector, action, close_method, capture=False):
        trigger = test_page.locator(selector).first
        assert trigger.get_attribute('aria-controls') == 'image-viewer'
        assert trigger.get_attribute('aria-haspopup') == 'dialog'
        thumbnail = trigger.locator('img')
        alt = thumbnail.get_attribute('alt')
        source = trigger.evaluate('a => a.href')
        assert thumbnail.evaluate('img => img.src') == source
        before = test_page.url
        if action == 'keyboard':
            trigger.focus()
            test_page.keyboard.press('Enter')
        elif action == 'touch':
            trigger.tap()
        else:
            trigger.click()
        dialog = test_page.locator('#image-viewer')
        img = dialog.locator('.image-viewer-stage img')
        assert dialog.is_visible()
        assert dialog.get_attribute('aria-labelledby') == 'image-viewer-title'
        assert dialog.locator('#image-viewer-title').inner_text() == viewer_titles[code]
        assert test_page.get_by_role('dialog', name=viewer_titles[code]).is_visible()
        assert dialog.locator('.image-viewer-bar').count() == 0
        assert dialog.locator('#image-viewer-title').evaluate('label => label.getBoundingClientRect().width <= 1 && label.getBoundingClientRect().height <= 1 && getComputedStyle(label).clipPath !== "none"')
        close = dialog.get_by_role('button', name=close_labels[code])
        assert close.evaluate('button => document.activeElement === button')
        assert img.get_attribute('alt') == alt
        assert img.get_attribute('src') == source
        # Measure the overlay only after the image has decoded and layout has
        # settled: the dialog initially uses its minimum 60px dimensions.
        img.evaluate('async image => { await image.decode(); await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))); }')
        bounds = close.bounding_box()
        assert bounds['width'] == 48 and bounds['height'] == 48
        assert img.evaluate('image => {const r=image.getBoundingClientRect();return image.naturalWidth > 0 && r.width > 0 && r.height > 0 && r.left >= 0 && r.right <= innerWidth && r.top >= 0 && r.bottom <= innerHeight && Math.abs((r.width/r.height)/(image.naturalWidth/image.naturalHeight)-1) < 0.03;}')
        assert test_page.url == before
        # Overlay is on top of the image, never in a separate header or gutter.
        photo = img.bounding_box()
        frame = dialog.bounding_box()
        assert abs(photo['x']-frame['x']) <= 1 and abs(photo['y']-frame['y']) <= 1
        assert abs(photo['width']-frame['width']) <= 1 and abs(photo['height']-frame['height']) <= 1
        assert 0 <= bounds['x']-photo['x']
        assert abs(bounds['y']-photo['y']-6) <= 1
        assert abs(photo['x']+photo['width']-bounds['x']-bounds['width']-6) <= 1
        if capture and os.environ.get('WEBSITE_QA_CAPTURE') == '1':
            Path('qa-proof').mkdir(exist_ok=True)
            test_page.screenshot(path='qa-proof/Tuxphone-Lightbox-Mobil.png', animations='disabled')
        # Clicking inside the lightbox leaves it open.
        if action == 'touch':
            img.tap()
        else:
            img.click()
        assert dialog.is_visible()
        if close_method == 'escape':
            test_page.keyboard.press('Escape')
        elif close_method == 'button':
            if action == 'touch':
                # Touch near the right edge of the large target, not just its glyph.
                test_page.touchscreen.tap(bounds['x']+bounds['width']-5,bounds['y']+bounds['height']/2)
            else:
                close.click()
        else:
            assert dialog.bounding_box()['x'] > 1 and dialog.bounding_box()['y'] > 1
            if action == 'touch':
                test_page.touchscreen.tap(1,1)
            else:
                test_page.mouse.click(1,1)
        dialog.wait_for(state='hidden')
        test_page.wait_for_function('(selector) => document.activeElement === document.querySelector(selector)', arg=selector)
        dialog.locator('.image-viewer-stage img').wait_for(state='detached')
        assert test_page.url == before
    for code in json.loads(Path('website/locales.json').read_text()):
        page.goto(url+code+'/')
        assert page.locator('html').get_attribute('lang')==code
        first, last, intro = hero[code]
        assert page.locator('#top h1').inner_text() == first + '\n' + last
        assert page.locator('#top h1 em').inner_text() == last
        assert page.locator('#top > div:first-child > p').inner_text() == intro
        old_first, old_last, old_intro = metadata[code]
        assert page.title() == f'Tuxphone · {old_first} {old_last}'
        assert page.locator('meta[name="description"]').get_attribute('content') == old_intro
        assert page.locator('meta[property="og:title"]').get_attribute('content') == f'Tuxphone · {old_first} {old_last}'
        assert page.locator('meta[property="og:description"]').get_attribute('content') == old_intro
        assert json.loads(page.locator('script[type="application/ld+json"]').text_content())['description'] == old_intro
        assert page.locator('.brand-credit').is_visible()
        assert page.locator('.brand-credit').inner_text() == {'de': 'Von Lioh Möller', 'en': 'By Lioh Möller', 'fr': 'Par Lioh Möller', 'it': 'Di Lioh Möller', 'es': 'De Lioh Möller', 'nl': 'Door Lioh Möller', 'pt': 'Por Lioh Möller', 'ja': '制作：Lioh Möller'}[code]
        tuxnews = page.locator('#tuxnews')
        assert tuxnews.get_by_role('heading', level=2).inner_text() == 'TuxNews'
        assert page.locator('nav a[href="#tuxnews"]').inner_text() == 'TuxNews'
        tuxnews_link = tuxnews.locator('a.cta[href="https://www.patreon.com/tuxnews"]')
        assert tuxnews_link.count() == 1 and tuxnews_link.is_visible()
        assert tuxnews_link.inner_text() == {"de":"TuxNews auf Patreon ↗","en":"TuxNews on Patreon ↗","fr":"TuxNews sur Patreon ↗","it":"TuxNews su Patreon ↗","es":"TuxNews en Patreon ↗","nl":"TuxNews op Patreon ↗","pt":"TuxNews no Patreon ↗","ja":"Patreon で TuxNews を読む ↗"}[code]
        assert tuxnews.locator('p').inner_text() == {"de":"Alle zwei Wochen Neuigkeiten aus der Entwicklung von Tuxphone und TuxOS, auf Deutsch und Englisch. Mit deiner Mitgliedschaft auf Patreon unterstützt du unsere Arbeit.","en":"Every two weeks, news from the development of Tuxphone and TuxOS, in German and English. Your Patreon membership helps support our work.","fr":"Toutes les deux semaines, des nouvelles du développement de Tuxphone et de TuxOS, en allemand et en anglais. Ton abonnement Patreon soutient notre travail.","it":"Ogni due settimane, notizie sullo sviluppo di Tuxphone e TuxOS, in tedesco e in inglese. Con il tuo abbonamento su Patreon sostieni il nostro lavoro.","es":"Cada dos semanas, novedades sobre el desarrollo de Tuxphone y TuxOS, en alemán e inglés. Con tu suscripción en Patreon apoyas nuestro trabajo.","nl":"Om de twee weken nieuws over de ontwikkeling van Tuxphone en TuxOS, in het Duits en Engels. Met je Patreon-lidmaatschap steun je ons werk.","pt":"A cada duas semanas, novidades sobre o desenvolvimento do Tuxphone e do TuxOS, em alemão e inglês. Com sua assinatura no Patreon, você apoia nosso trabalho.","ja":"Tuxphone と TuxOS の開発ニュースを、ドイツ語と英語で隔週お届けします。Patreon のメンバーシップを通じて開発を支援できます。"}[code]
        assert all(x in tuxnews.inner_text() for x in ('Tuxphone','TuxOS','Patreon'))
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
        connection = page.locator('#kde-connect')
        connect_copy = kde_connect[code]
        assert connection.get_attribute('aria-labelledby') == 'kde-connect-title'
        assert connection.get_by_role('heading', level=2).inner_text() == connect_copy['heading']
        assert connection.locator('p').all_inner_texts() == [connect_copy['intro'], connect_copy['details']]
        for link_url, label in [('https://tuxos.spacefun.ch/', 'tuxos'), ('https://kdeconnect.kde.org/', 'learn')]:
            assert connection.locator(f'a[href="{link_url}"]').inner_text() == connect_copy[label] + ' ↗'
        section = page.locator('#apps')
        copy = programmes[code]
        assert section.locator('h2').inner_text() == copy['heading']
        assert page.locator('nav a[href="#apps"]').inner_text() == copy['nav']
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
        assert icon.evaluate('img => !img.closest("a[data-lightbox]")')
        assert page.locator('a[data-lightbox]').count() == len(expected) + 4
        assert page.locator('.programme-shot[data-lightbox]').count() == 4
        assert page.locator('.installer-shot[data-lightbox]').count() == len(expected)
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
            assert image.evaluate('img => img.parentElement.getAttribute("href")') == image.get_attribute('src')
            image.evaluate('async img => { img.loading="eager"; await img.decode() }')
            assert image.evaluate('img => img.naturalWidth > 0')
        for width in [320,375,390,1280]:
            page.set_viewport_size(dict(width=width,height=850))
            page.evaluate("document.fonts.ready")
            assert page.locator('#top > div:first-child').evaluate("""el => [...el.querySelectorAll('h1, p, .cta, .watch')].every(node => {
                const r = node.getBoundingClientRect(); return r.width > 0 && r.left >= 0 && r.right <= innerWidth + 1 && node.scrollWidth <= node.clientWidth + 1;
            })"""), (code, width, "hero text or actions overflow")
            page.click('#language')
            menu = page.locator('#language-menu')
            assert menu.is_visible() and page.locator('#language').get_attribute('aria-expanded') == 'true'
            assert menu.locator('button').count() == 8
            selected = menu.locator('[aria-checked="true"]')
            assert selected.get_attribute('lang') == code
            assert selected.evaluate('item => document.activeElement === item')
            assert menu.evaluate('menu => {const r=menu.getBoundingClientRect();return r.left >= 0 && r.right <= innerWidth && r.top >= 0 && r.bottom <= innerHeight}')
            page.keyboard.press('Home')
            assert menu.locator('button').first.evaluate('item => document.activeElement === item')
            page.keyboard.press('End')
            assert menu.locator('button').last.evaluate('item => document.activeElement === item')
            page.keyboard.press('Escape')
            assert not menu.is_visible() and page.locator('#language').get_attribute('aria-expanded') == 'false'
            assert page.locator('#language').evaluate('button => document.activeElement === button')
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), (code,width)
            assert images.evaluate_all("imgs => imgs.every(i => i.getBoundingClientRect().right <= innerWidth)")
            assert tuxnews.locator('h2, p, a').evaluate_all(
                "els => els.every(e => e.getBoundingClientRect().left >= 0 && e.getBoundingClientRect().right <= innerWidth)")
            assert tuxnews_link.bounding_box()['height'] >= 44
            assert connection.locator('h2, p, a').evaluate_all(
                "els => els.every(e => e.getBoundingClientRect().left >= 0 && e.getBoundingClientRect().right <= innerWidth)")
            assert section.locator('.programme-card, .programme-shot').evaluate_all(
                "els => els.every(e => e.getBoundingClientRect().left >= 0 && e.getBoundingClientRect().right <= innerWidth)")
            assert section.locator('.programmes-grid').evaluate(
                "grid => getComputedStyle(grid).gridTemplateColumns.split(' ').length") == (1 if width < 820 else 2)
        # The canonical anchor and the legacy URL align with the section in
        # desktop and touch viewports; opening screenshots never changes the URL.
        page.set_viewport_size(dict(width=1280,height=850))
        check_anchor(page, code)
        exercise_viewer(page, code, '.programme-shot', 'keyboard', 'escape')
        exercise_viewer(page, code, '.installer-shot', 'mouse', 'backdrop')
        mobile_page.set_viewport_size({'width':390,'height':844})
        check_anchor(mobile_page, code)
        exercise_viewer(mobile_page, code, '.programme-shot', 'touch', 'button', capture=(code=='de'))
        exercise_viewer(mobile_page, code, '.installer-shot', 'touch', 'backdrop')
        mobile_page.set_viewport_size({'width':320,'height':640})
        mobile_page.goto(url+code+'/?menu=1#apps')
        mobile_page.locator('#language').tap()
        mobile_menu = mobile_page.locator('#language-menu')
        assert mobile_menu.is_visible() and mobile_menu.locator('[aria-checked="true"]').get_attribute('lang') == code
        assert mobile_menu.evaluate('menu => {const r=menu.getBoundingClientRect();return r.left >= 0 && r.right <= innerWidth && r.top >= 0 && r.bottom <= innerHeight}')
        # Select a different locale by touch; keep the existing anchor and query.
        other = 'ja' if code != 'ja' else 'de'
        mobile_menu.locator(f'button[lang="{other}"]').tap()
        mobile_page.wait_for_url(url+other+'/?menu=1#apps')
        assert not mobile_page.locator('#language-menu').is_visible()
        check_anchor(mobile_page, code)
        exercise_viewer(mobile_page, code, '.programme-shot', 'touch', 'button')
        exercise_viewer(mobile_page, code, '.installer-shot', 'touch', 'backdrop')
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
    # Links still open the original screenshot when scripts are unavailable.
    fallback_page = browser.new_page(java_script_enabled=False)
    fallback_page.goto(url+'de/#apps')
    fallback_src = fallback_page.locator('.programme-shot').first.evaluate('a => a.href')
    fallback_page.locator('.programme-shot').first.click()
    fallback_page.wait_for_url(fallback_src)
    fallback_page.close()
    assert not errors,errors
    browser.close()
server.shutdown()
