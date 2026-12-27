"""Run from the repository root with Python 3.10+ and pandoc."""
from pathlib import Path
from html import escape as esc, unescape
import json, re, shutil, subprocess, hashlib, urllib.parse

IMAGE_VIEWER_TITLE = {'de': 'Screenshot ansehen', 'en': 'View screenshot', 'fr': 'Voir la capture d’écran', 'it': 'Visualizza screenshot', 'es': 'Ver captura de pantalla', 'nl': 'Schermafbeelding bekijken', 'pt': 'Ver captura de tela', 'ja': 'スクリーンショットを見る'}

AUTHOR_CREDIT = {'de': 'Von Lioh Möller', 'en': 'By Lioh Möller', 'fr': 'Par Lioh Möller', 'it': 'Di Lioh Möller', 'es': 'De Lioh Möller', 'nl': 'Door Lioh Möller', 'pt': 'Por Lioh Möller', 'ja': '制作：Lioh Möller'}

src, out = Path('website'), Path('_site')
if out.exists():
    shutil.rmtree(out)
out.mkdir()
for path in [src/'site.css',src/'site.js',src/'icon.png',src/'social.jpg',Path('mobile/solar-system.jpg'),Path('mobile/CREDITS')]:
    shutil.copy(path,out/path.name)
style_version = hashlib.sha256((src/'site.css').read_bytes()).hexdigest()[:12]
script_version = hashlib.sha256((src/'site.js').read_bytes()).hexdigest()[:12]
shutil.copytree('docs/installer',out/'docs/installer',dirs_exist_ok=True)
names = json.loads((src/'locales.json').read_text())
programmes = json.loads((src/'programmes.json').read_text())
assert set(programmes) == set(names), 'Programme translations must cover the website locales exactly'
kde_connect = json.loads((src/'kde-connect.json').read_text())
assert set(kde_connect) == set(names), 'KDE Connect translations must cover the website locales exactly'
assert all(set(copy) == {'heading','intro','details','tuxos','learn'} and all(copy.values())
           for copy in kde_connect.values()), 'Incomplete KDE Connect translation'
programme_assets = {
    'tuxupdate': (),
    'backup': ('backup.png', 'restore.png'),
    'profile': ('profile.png',),
    'setup': ('setup.png',),
}
programme_dir = out/'programmes'
programme_dir.mkdir()
for asset in ('tuxupdate.svg', *(a for assets in programme_assets.values() for a in assets)):
    shutil.copyfile(src/'programmes'/asset, programme_dir/asset)

def programme_url(asset):
    digest = hashlib.sha256((src/'programmes'/asset).read_bytes()).hexdigest()[:16]
    return f'../programmes/{asset}?v={digest}'

def programme_cards(language):
    app_text = programmes[language]['apps']
    assert list(app_text) == list(programme_assets), language
    cards = []
    for key, assets in programme_assets.items():
        app = app_text[key]
        assert app['title'] and app['text'] and len(app['alt']) == len(assets) and all(app['alt']), (language,key)
        images = ''
        for asset, alt in zip(assets, app['alt']):
            image = programme_url(asset)
            images += f'<a class="programme-shot" href="{image}" data-lightbox aria-haspopup="dialog" aria-controls="image-viewer"><img src="{image}" alt="{esc(alt)}" width="720" height="1280" loading="lazy" decoding="async"></a>'
        if not assets:
            images = f'<img class="programme-icon" src="{programme_url("tuxupdate.svg")}" alt="" width="256" height="256" loading="lazy">'
        link = ''
        if key in ('setup', 'tuxupdate'):
            link_target = '#install' if key == 'setup' else 'https://github.com/LiohMoeller/Tuxupdate'
            assert app['link'], (language,key)
            link = f'<a class="programme-link" href="{link_target}">{esc(app["link"])} →</a>'
        cards.append(f'<div class="programme-card" data-programme="{key}"><div><h3>{esc(app["title"])}</h3><p>{esc(app["text"])}</p>{link}</div><div class="programme-media">{images}</div></div>')
    return ''.join(cards)
texts = {}
for line in (src/'text.tsv').read_text().splitlines():
    key,*values = line.split('|')
    assert len(values)==18 and all(values)
    texts[key] = list(map(esc,values))
hero_text = json.loads((src/'hero.json').read_text())
assert set(hero_text) == set(names) and all(len(row) == 3 and all(row) for row in hero_text.values())
mobile = json.loads(Path('mobile/languages.json').read_text())
codes = [row['locale'] for row in mobile]
codes += re.findall(r"'([a-z]{2}_[A-Z]{2})\.UTF-8'", Path('mobile/install.chroot').read_text())
for raw in codes:
    code = raw.split('_')[0]
    if code not in names:
        print('::warning::New locale '+code+' needs website translation review')
        if code in texts:
            names[code] = code
repo = 'https://github.com/LiohMoeller/Tuxphone'
community = 'https://spacefun.ch/community'
docs = {}
devices = {}
localized_devices = {}
warnings = {}
sources = []

def render(markdown):
    return subprocess.check_output(
        ['pandoc','-f','gfm-raw_html','-t','html5','--wrap=none','--no-highlight'],
        input=markdown, text=True).strip()

for language in names:
    filename = 'README.md' if language == 'de' else f'README.{language}.md'
    source = Path(filename).read_text()
    sources.append(source.encode())
    # The alert can precede the device table or sit in the installation guide.
    alert = re.search(r'^> \[!WARNING\]\n((?:> [^\n]+(?:\n|$))+)', source, re.M)
    assert alert, f'{filename}: missing installation warning'
    warnings[language] = render(re.sub(r'^> ', '', alert[1], flags=re.M))
    source = source[:alert.start()] + source[alert.end():]
    sections = re.split(r'^## ',source,flags=re.M)[1:]
    table,*guide = sections
    localized_devices[language] = {}
    for row in re.findall(r'^\|(.+)\|\s*$', table, re.M)[2:]:
        cells = [v.strip() for v in row.strip().strip('|').split('|')]
        if len(cells) < 3:
            raise ValueError(f'{filename}: malformed device row: {row}')
        model, profile, status = cells[0], cells[-2], cells[-1]
        localized_devices[language][model] = status
    assert localized_devices[language], f'{filename}: no device data'
    if language == 'de':
        devices.update(localized_devices[language])
    assert 'releases/latest' in guide[0], filename
    docs[language] = []
    for index, section in enumerate(guide):
        title, body = section.split('\n',1)
        # Some translations use a linked download heading.
        title = re.sub(r'\[([^]]+)\]\([^)]+\)', r'\1', title)
        body = body.replace('](mobile/CREDITS)','](../CREDITS)')
        images = re.findall(r'!\[([^]]+)\]\((docs/installer/[^)]+)\)', body)
        if index == 0:
            assert images, f'{filename}: no installer screenshots'
        for description, image in images:
            assert description.strip(), f'{filename}: missing alt text for {image}'
            assert image.startswith(f'docs/installer/{language}/') and Path(image).is_file(), image
        def version_image(match):
            alt, image = match.group(1), match.group(2)
            digest = hashlib.sha256(Path(image).read_bytes()).hexdigest()[:16]
            target = f'../{image}?v={digest}'
            return f'[![{alt}]({target})]({target})'
        body = re.sub(r'!\[([^]]+)\]\((docs/installer/[^)]+)\)', version_image, body)
        html = render(body).replace('<img ', '<img loading="lazy" ')
        # Only original installer captures receive lightbox controls. The href
        # remains the unchanged, content-versioned original when JS is absent.
        html = re.sub(r'<a href="(\.\./docs/installer/[^"]+)">(?=<img )',
                      r'<a href="\1" class="installer-shot" data-lightbox aria-haspopup="dialog" aria-controls="image-viewer">', html)
        if index == 0:
            docs[language].append(f'<div class="manual"><h3>{esc(title)}</h3>{html}</div>')
        else:
            docs[language].append(f'<details lang="{language}"><summary>{esc(title)}</summary>{html}</details>')
# The localized public tables are authoritative; devices.tsv can contain
# experimental hardware used for image construction and defensive recognition.
assert all(len(items) == len(devices) for items in localized_devices.values())
digest = hashlib.sha256(b''.join(sources)).hexdigest()
if digest != (src/'reviewed.sha256').read_text().strip():
    print('::warning::README changed. Review landing page summaries in website/text.tsv, then update website/reviewed.sha256 to '+digest)
# Donation text is maintained for every supported website language.
support_text = {
  "de": [
    "Tuxphone unterstützen",
    "Freie Software braucht Unterstützung",
    "Tuxphone ist kostenlos und unabhängig. Entwicklung, Hardwaretests und die Infrastruktur für Updates kosten Zeit und Geld. Deine Spende macht es möglich, Tuxphone weiterzuentwickeln. Auch kleine, regelmässige Beiträge helfen.",
    "Mit PayPal spenden",
    "Mit Liberapay spenden",
    "Per Banküberweisung",
    "Kontoinhaber",
    "Mit GNU Taler spenden",
    "Auch KDE unterstützen"
  ],
  "en": [
    "Support Tuxphone",
    "Free software needs your support",
    "Tuxphone is free and independent. Development, hardware testing and update infrastructure take time and money. Your donation helps keep Tuxphone going. Even small, recurring contributions make a difference.",
    "Donate with PayPal",
    "Donate with Liberapay",
    "Bank transfer",
    "Account holder",
    "Donate with GNU Taler",
    "Support KDE too"
  ],
  "fr": [
    "Soutenir Tuxphone",
    "Le logiciel libre a besoin de soutien",
    "Tuxphone est gratuit et indépendant. Le développement, les tests matériels et l’infrastructure de mise à jour demandent du temps et de l’argent. Votre don permet de poursuivre le projet. Même un petit don régulier fait la différence.",
    "Faire un don via PayPal",
    "Faire un don via Liberapay",
    "Par virement bancaire",
    "Titulaire du compte",
    "Faire un don via GNU Taler",
    "Soutenir aussi KDE"
  ],
  "it": [
    "Sostieni Tuxphone",
    "Il software libero ha bisogno di sostegno",
    "Tuxphone è gratuito e indipendente. Lo sviluppo, i test hardware e l’infrastruttura degli aggiornamenti richiedono tempo e denaro. La tua donazione aiuta il progetto a proseguire. Anche piccoli contributi regolari fanno la differenza.",
    "Dona con PayPal",
    "Dona con Liberapay",
    "Bonifico bancario",
    "Intestatario del conto",
    "Dona con GNU Taler",
    "Sostieni anche KDE"
  ],
  "es": [
    "Apoya Tuxphone",
    "El software libre necesita apoyo",
    "Tuxphone es gratuito e independiente. El desarrollo, las pruebas de hardware y la infraestructura de actualizaciones requieren tiempo y dinero. Tu donación ayuda a que Tuxphone siga adelante. Incluso las pequeñas aportaciones periódicas cuentan.",
    "Dona con PayPal",
    "Dona con Liberapay",
    "Transferencia bancaria",
    "Titular de la cuenta",
    "Dona con GNU Taler",
    "Apoya también a KDE"
  ],
  "nl": [
    "Steun Tuxphone",
    "Vrije software heeft steun nodig",
    "Tuxphone is gratis en onafhankelijk. Ontwikkeling, hardwaretests en update-infrastructuur kosten tijd en geld. Je donatie helpt Tuxphone verder te ontwikkelen. Ook kleine, regelmatige bijdragen maken een verschil.",
    "Doneer met PayPal",
    "Doneer met Liberapay",
    "Bankoverschrijving",
    "Rekeninghouder",
    "Doneer met GNU Taler",
    "Steun ook KDE"
  ],
  "pt": [
    "Apoie o Tuxphone",
    "O software livre precisa de apoio",
    "O Tuxphone é gratuito e independente. O desenvolvimento, os testes de hardware e a infraestrutura de atualizações exigem tempo e dinheiro. Sua doação ajuda o projeto a continuar. Mesmo pequenas contribuições regulares fazem a diferença.",
    "Doe via PayPal",
    "Doe via Liberapay",
    "Transferência bancária",
    "Titular da conta",
    "Doe via GNU Taler",
    "Apoie também o KDE"
  ],
  "ja": [
    "Tuxphone を支援する",
    "自由なソフトウェアには支援が必要です",
    "Tuxphone は無料で独立したプロジェクトです。開発、実機テスト、アップデートの基盤には時間と費用がかかります。皆様の寄付が Tuxphone の継続的な開発を支えます。少額でも継続的な支援が大きな力になります。",
    "PayPal で寄付",
    "Liberapay で寄付",
    "銀行振込",
    "口座名義",
    "GNU Taler で寄付",
    "KDE も支援する"
  ]
}
assert set(names) <= set(support_text)
tuxnews_text = {
  "de": [
    "Alle zwei Wochen Neuigkeiten aus der Entwicklung von Tuxphone und TuxOS, auf Deutsch und Englisch. Mit deiner Mitgliedschaft auf Patreon unterstützt du unsere Arbeit.",
    "TuxNews auf Patreon"
  ],
  "en": [
    "Every two weeks, news from the development of Tuxphone and TuxOS, in German and English. Your Patreon membership helps support our work.",
    "TuxNews on Patreon"
  ],
  "fr": [
    "Toutes les deux semaines, des nouvelles du développement de Tuxphone et de TuxOS, en allemand et en anglais. Ton abonnement Patreon soutient notre travail.",
    "TuxNews sur Patreon"
  ],
  "it": [
    "Ogni due settimane, notizie sullo sviluppo di Tuxphone e TuxOS, in tedesco e in inglese. Con il tuo abbonamento su Patreon sostieni il nostro lavoro.",
    "TuxNews su Patreon"
  ],
  "es": [
    "Cada dos semanas, novedades sobre el desarrollo de Tuxphone y TuxOS, en alemán e inglés. Con tu suscripción en Patreon apoyas nuestro trabajo.",
    "TuxNews en Patreon"
  ],
  "nl": [
    "Om de twee weken nieuws over de ontwikkeling van Tuxphone en TuxOS, in het Duits en Engels. Met je Patreon-lidmaatschap steun je ons werk.",
    "TuxNews op Patreon"
  ],
  "pt": [
    "A cada duas semanas, novidades sobre o desenvolvimento do Tuxphone e do TuxOS, em alemão e inglês. Com sua assinatura no Patreon, você apoia nosso trabalho.",
    "TuxNews no Patreon"
  ],
  "ja": [
    "Tuxphone と TuxOS の開発ニュースを、ドイツ語と英語で隔週お届けします。Patreon のメンバーシップを通じて開発を支援できます。",
    "Patreon で TuxNews を読む"
  ]
}
assert set(tuxnews_text) == set(names) and all(len(row) == 2 and all(row) for row in tuxnews_text.values())
base = 'https://tuxphone.spacefun.ch/'
(out/'CNAME').write_text('tuxphone.spacefun.ch\n')
links = ''.join(f'<link rel="alternate" hreflang="{c}" href="{base}{c}/">' for c in names)
for code,label in names.items():
    language = code[:2]
    a,b,intro,models,check,install,explore,t1,p1,t2,p2,t3,p3,dev,download,watch,tour,close = texts[language]
    hero_first, hero_last, hero_intro = map(esc, hero_text[language])
    support, appeal, why, paypal, liberapay, bank, holder, taler, kde = map(esc, support_text[language])
    tuxnews_intro, tuxnews_cta = map(esc, tuxnews_text[language])
    programme_nav, programme_heading, programme_intro, programme_caption = (esc(programmes[language][key]) for key in ('nav','heading','intro','caption'))
    programme_html = programme_cards(language)
    connect_heading, connect_intro, connect_details, connect_tuxos, connect_learn = (
        esc(kde_connect[language][key]) for key in ('heading','intro','details','tuxos','learn')
    )
    options = ''.join(f'<button lang="{c}" role="menuitemradio" aria-checked="{str(c==code).lower()}">{esc(n)}</button>' for c,n in names.items())
    features = ''.join(f'<div><b>{t}</b>{p}</div>' for t,p in [(t1,p1),(t2,p2),(t3,p3)])
    rows = ''
    for model,status in localized_devices[language].items():
        state = esc(status)
        style = 'preview' if status=='Preview' else 'pending'
        rows += f'<li>{esc(model)}<span class="{style}">{state}</span></li>'
    manual,*more = docs[language]
    # Preserve the original German media URLs shared when the tour launched.
    video_dir = Path('video') if language == 'de' else Path('video') / language
    (out / video_dir).mkdir(parents=True, exist_ok=True)
    prefix = '' if language == 'de' else language + '-'
    for asset in ('Homepage.mp4', 'Hochformat.mp4', 'Poster.webp'):
        filename = 'Tuxphone-' + asset
        source = src / 'video' / (prefix + filename)
        assert source.is_file() and source.stat().st_size, f'Missing tour asset: {source}'
        shutil.copy(source, out / video_dir / filename)
    schema = json.dumps({
        "@context": "https://schema.org", "@type": "SoftwareApplication",
        "@id": base + "#software", "name": "Tuxphone", "url": base + code + "/",
        "description": unescape(intro), "inLanguage": code,
        "applicationCategory": "UtilitiesApplication", "operatingSystem": "Debian Linux",
        "image": base + "social.jpg", "sameAs": repo,
        "softwareRequirements": "; ".join(f"{model}: {status}" for model, status in localized_devices[language].items()),
        "installUrl": repo + "-Installer/releases/latest",
    }, ensure_ascii=True).replace("<", r"\u003c")
    page = f"""<!doctype html>
<html lang="{code}"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Tuxphone · {a} {b}</title><meta name="description" content="{intro}">
<meta name="theme-color" content="#090e19">
<meta property="og:type" content="website">
<meta property="og:site_name" content="Tuxphone">
<meta property="og:title" content="Tuxphone · {a} {b}">
<meta property="og:description" content="{intro}">
<meta property="og:url" content="{base}{code}/">
<meta property="og:image" content="{base}social.jpg">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta property="og:image:alt" content="Tuxphone · Linux · Plasma Mobile">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:image" content="{base}social.jpg">
<link rel="canonical" href="{base}{code}/">{links}
<link rel="alternate" hreflang="x-default" href="{base}">
<link rel="icon" href="../icon.png"><link rel="stylesheet" href="../site.css?v={style_version}">
<script type="application/ld+json">{schema}</script>
<script defer src="../site.js?v={script_version}"></script></head>
<body><main>
<header><a class="brand" href="#top"><img src="../icon.png" alt=""><span class="brand-label"><span>TUXPHONE</span><span class="brand-credit">{esc(AUTHOR_CREDIT[code])}</span></span></a>
<nav><a href="#devices">{models}</a><a href="#apps">{programme_nav}</a><a href="#install">{install}</a><a href="#explore">{explore}</a><a href="#tuxnews">TuxNews</a><a href="#support">{support}</a><a href="{community}">Spacefun Community ↗</a></nav>
<div class="language-picker"><button id="language" aria-expanded="false" aria-haspopup="menu" aria-controls="language-menu">{esc(label)}</button>
<div id="language-menu" role="menu" aria-labelledby="language" hidden>{options}</div></div></header>
<article id="top"><div><small>DEBIAN · PLASMA MOBILE · IMMUTABLE</small>
<h1>{hero_first}<br><em>{hero_last}</em></h1><p>{hero_intro}</p>
<div class="actions"><a class="cta" href="#devices">{check}　→</a>
<a class="watch" href="../{video_dir}/Tuxphone-Homepage.mp4" aria-haspopup="dialog" aria-controls="tour">
<span class="play" aria-hidden="true"></span>{watch} <span class="duration">0:41</span></a></div></div>
<div class="orbit"><a class="phone" href="../{video_dir}/Tuxphone-Hochformat.mp4" aria-haspopup="dialog" aria-controls="tour" aria-label="{watch} · {tour}">
<span aria-hidden="true">10:42</span><span class="play" aria-hidden="true"></span></a></div></article>
<dialog id="tour" aria-labelledby="tour-title">
<div class="tour-bar"><strong id="tour-title">{tour}</strong>
<form method="dialog"><button aria-label="{close}" autofocus>×</button></form></div>
<video controls playsinline preload="none" data-poster="../{video_dir}/Tuxphone-Poster.webp" aria-labelledby="tour-title" lang="{code}"></video>
<a class="video-fallback" href="../{video_dir}/Tuxphone-Homepage.mp4" hidden>{watch} ↗</a>
</dialog>
<dialog id="image-viewer" aria-labelledby="image-viewer-title">
<span class="image-viewer-label" id="image-viewer-title">{esc(IMAGE_VIEWER_TITLE[language])}</span>
<div class="image-viewer-stage"></div>
<form class="image-viewer-close" method="dialog"><button aria-label="{close}" autofocus type="submit">×</button></form>
</dialog>
<div class="features">{features}</div>
<section id="devices"><h2>{models}</h2><ul class="models">{rows}</ul></section>
<section id="apps" aria-labelledby="programmes-title">
<span id="programmes" class="section-alias" aria-hidden="true"></span>
<h2 id="programmes-title">{programme_heading}</h2>
<p>{programme_intro}</p>
<div class="programmes-grid">{programme_html}</div>
<p class="programme-caption">{programme_caption}</p>
</section>
<section id="kde-connect" aria-labelledby="kde-connect-title">
<h2 id="kde-connect-title">{connect_heading}</h2>
<p>{connect_intro}</p><p>{connect_details}</p>
<div class="actions"><a href="https://tuxos.spacefun.ch/">{connect_tuxos} ↗</a><a href="https://kdeconnect.kde.org/">{connect_learn} ↗</a></div>
</section>
<section id="install"><small>INSTALLER · ALPHA</small><h2>{install}</h2>
<div class="warning">{warnings[language]}</div>
<p><a href="{repo}-Installer/releases/latest">{download} ↗</a></p>{manual}</section>
<section id="explore"><h2>{explore}</h2>{''.join(more)}</section>
<section id="tuxnews" aria-labelledby="tuxnews-title">
<h2 id="tuxnews-title">TuxNews</h2>
<p>{tuxnews_intro}</p>
<div class="actions"><a class="cta" href="https://www.patreon.com/tuxnews">{tuxnews_cta} ↗</a></div>
</section>
<section id="support" aria-labelledby="support-title">
<h2 id="support-title">{support}</h2>
<p><strong>{appeal}</strong> {why}</p>
<div class="actions"><a class="cta" href="https://www.paypal.com/donate/?hosted_button_id=ZDGRBW8FZWWQS">{paypal}</a>
<a class="cta" href="https://liberapay.com/Lioh/">{liberapay}</a>
<a href="taler://pay-template/my.taler-ops.ch/instances/liohmoeller/donate">{taler}</a></div>
<details><summary>{bank}</summary>
<p>{holder}: LIOH MÖLLER<br>IBAN: DE66 1001 1001 2629 7105 30<br>BIC: NTSBDEB1XXX</p></details>
<p><a href="https://kde.org/donate/">{kde} ↗</a></p>
</section>
<footer><a href="{community}">Spacefun Community ↗</a><a href="{repo}">GitHub ↗</a><a href="../CREDITS">NASA · pulpoff</a></footer>
</main></body></html>"""
    if code=="de-CH":
        page = re.sub(r'(?<=>)([^<]+)',lambda m:m[0].replace('ß','ss'),page)
    assert page.count('role="menuitemradio"')==len(names) and page.count(community)==2
    folder = out/code
    folder.mkdir(exist_ok=True)
    (folder/'index.html').write_text(page)
    if code=='en':
        (out/'index.html').write_text(page.replace('<body>','<body data-root>').replace('="../','="./'))
print(len(names),'locales,',len(devices),'devices')

# Preserve previously shared regional URLs, including section anchors.
legacy = ['de-DE', 'de-CH', 'de-AT', 'en-US', 'en-GB', 'fr-FR', 'fr-CH', 'it-IT', 'it-CH', 'es-ES', 'nl-NL', 'pt-BR', 'ja-JP']
for tag in legacy:
    lang = tag.split('-')[0]
    folder = out/tag
    folder.mkdir(exist_ok=True)
    (folder/'index.html').write_text(f"""<!doctype html><html lang="{lang}">
<meta charset="utf-8"><title>Tuxphone</title>
<link rel="canonical" href="{base}{lang}/">
<script>location.replace('../{lang}/' + location.search + location.hash)</script>
<noscript><meta http-equiv="refresh" content="0;url=../{lang}/"></noscript>
<a href="../{lang}/">{names[lang]}</a></html>""")

# Discovery files derive from the same localized README data as the website.
(out/'robots.txt').write_text('User-agent: *\nAllow: /\n\nSitemap: ' + base + 'sitemap.xml\n', encoding='utf-8')
(out/'sitemap.xml').write_text('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">' + ''.join(f'<url><loc>{base}{code}/</loc></url>' for code in names) + '</urlset>\n', encoding='utf-8')
(out/'llms.txt').write_text('# Tuxphone\n\nDebian Linux for smartphones with KDE Plasma Mobile. Experimental preview; installing erases user data. Check exact model compatibility and installation warnings before proceeding.\n\n## Devices (see current website)\n\n' + ''.join(f'- {model}: {status}\n' for model, status in localized_devices['en'].items()) + '\n## Links\n\n- [Website](' + base + ')\n- [Installer](' + repo + '-Installer/releases/latest)\n- [Source and current documentation](' + repo + ')\n', encoding='utf-8')
