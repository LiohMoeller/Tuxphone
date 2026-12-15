"""Run from the repository root with Python 3.10+ and pandoc."""
from pathlib import Path
from html import escape as esc
import json, re, shutil, subprocess, hashlib

src, out = Path('website'), Path('_site')
out.mkdir(exist_ok=True)
for path in [src/'site.css',src/'site.js',src/'icon.png',Path('mobile/solar-system.jpg'),Path('mobile/CREDITS')]:
    shutil.copy(path,out/path.name)
shutil.copytree('docs/installer',out/'docs/installer',dirs_exist_ok=True)
names = json.loads((src/'locales.json').read_text())
texts = {}
for line in (src/'text.tsv').read_text().splitlines():
    key,*values = line.split('|')
    assert len(values)==17 and all(values)
    texts[key] = list(map(esc,values))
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
for language, filename in [('de','README.md'),('en','README.en.md')]:
    source = Path(filename).read_text()
    sections = re.split(r'^## ',source,flags=re.M)[1:]
    table,*guide = sections
    if language == 'de':
        for row in re.findall(r'^\|(.+)\|\s*$',table,re.M)[2:]:
            model,profile,status = [v.strip() for v in row.split('|')]
            devices[model] = status
        assert devices
    assert 'Installer' in guide[0] or 'installer' in guide[0]
    assert '[!WARNING]' in guide[0] and 'releases/latest' in guide[0]
    docs[language] = []
    for section in guide:
        title, body = section.split('\n',1)
        body = body.replace('> [!WARNING]\n','').replace('](mobile/CREDITS)','](../CREDITS)')
        for image in re.findall(r'!\[.*?\]\((docs/installer/[^)]+)\)',body):
            assert Path(image).is_file(), image
        body = body.replace('](docs/installer/','](../docs/installer/')
        html = subprocess.check_output(['pandoc','-f','gfm-raw_html','-t','html5','--wrap=none','--no-highlight'],input=body,text=True)
        docs[language].append(f'<details lang="{language}"><summary>{esc(title)}</summary>{html.replace("<img ","<img loading=lazy ")}</details>')
for row in Path('devices.tsv').read_text().splitlines():
    if not row or row.startswith('#'): continue
    profile,identifier,model = row.split('\t')
    key = f"{model} ({identifier.split(',')[-1]})"
    devices.setdefault(key,'In Entwicklung')
digest = hashlib.sha256(Path('README.md').read_bytes()+Path('README.en.md').read_bytes()).hexdigest()
if digest != (src/'reviewed.sha256').read_text().strip():
    print('::warning::README changed. Review translated summaries and warnings in website/text.tsv, then update website/reviewed.sha256 to '+digest)
base = 'https://liohmoeller.github.io/Tuxphone/'
links = ''.join(f'<link rel="alternate" hreflang="{c}" href="{base}{c}/">' for c in names)
for code,label in names.items():
    language = code[:2]
    a,b,intro,models,check,install,explore,t1,p1,t2,p2,t3,p3,dev,warning,guide,download = texts[language]
    options = ''.join(f'<button lang="{c}" role="menuitemradio" aria-checked="{str(c==code).lower()}">{esc(n)}</button>' for c,n in names.items())
    features = ''.join(f'<div><b>{t}</b>{p}</div>' for t,p in [(t1,p1),(t2,p2),(t3,p3)])
    rows = ''
    for model,status in devices.items():
        state = dev if status=='In Entwicklung' else esc(status)
        style = 'preview' if status=='Preview' else 'pending'
        rows += f'<li>{esc(model)}<span class="{style}">{state}</span></li>'
    manual,*more = docs['de' if language=='de' else 'en']
    page = f"""<!doctype html>
<html lang="{code}"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Tuxphone · {a} {b}</title><meta name="description" content="{intro}">
<meta name="theme-color" content="#090e19">
<link rel="canonical" href="{base}{code}/">{links}
<link rel="alternate" hreflang="x-default" href="{base}">
<link rel="icon" href="../icon.png"><link rel="stylesheet" href="../site.css">
<script defer src="../site.js"></script></head>
<body><main>
<header><a class="brand" href="#top"><img src="../icon.png" alt="">TUXPHONE</a>
<nav><a href="#devices">{models}</a><a href="#install">{install}</a><a href="#explore">{explore}</a><a href="{community}">Spacefun Community ↗</a></nav>
<div class="language-picker"><button id="language" aria-expanded="false" aria-haspopup="menu" aria-controls="language-menu">{esc(label)}</button>
<div id="language-menu" role="menu" aria-labelledby="language" hidden>{options}</div></div></header>
<article id="top"><div><small>DEBIAN · PLASMA MOBILE · PREVIEW</small>
<h1>{a}<br><em>{b}</em></h1><p>{intro}</p><a class="cta" href="#devices">{check}　→</a></div>
<div class="orbit" aria-hidden="true"><div class="phone">10:42</div></div></article>
<div class="features">{features}</div>
<section id="devices"><h2>{models}</h2><ul class="models">{rows}</ul></section>
<section id="install"><small>INSTALLER · ALPHA</small><h2>{install}</h2>
<p class="warning">{warning}</p><p>{guide}</p>{manual}
<p><a href="{repo}-Installer/releases/latest">{download} ↗</a></p></section>
<section id="explore"><h2>{explore}</h2><p>{guide}</p>{''.join(more)}</section>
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
