"""Fail closed on public Tuxphone website contract drift; verify deployed bytes."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from html import unescape
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import subprocess
import time
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

BASE = "https://tuxphone.spacefun.ch/"
REPO = "https://github.com/LiohMoeller/Tuxphone"
INSTALLER = REPO + "-Installer/releases/latest"
LOCALES = ("de", "en", "fr", "it", "es", "nl", "pt", "ja")
PUBLIC = (
    ("OnePlus 6 (enchilada)", "sdm845", "Preview"),
    ("Google Pixel 3a (sargo)", "sdm670", "Preview"),
    ("Fairphone 5 (fp5)", "sc7280", None),
)
PENDING = dict(zip(LOCALES, (
    "In Entwicklung", "In development", "En développement", "In sviluppo",
    "En desarrollo", "In ontwikkeling", "Em desenvolvimento", "開発中",
), strict=True))
ATTRIBUTION = dict(zip(LOCALES, (
    "Von Lioh Möller", "By Lioh Möller", "Par Lioh Möller", "Di Lioh Möller",
    "De Lioh Möller", "Door Lioh Möller", "Por Lioh Möller", "制作：Lioh Möller",
), strict=True))
INSTALLER_ASSETS = (
    "TuxPhone-Installer-x86_64.AppImage", "tuxphone-installer_amd64.deb",
    "TuxPhone-Installer-Windows-x64.exe", "TuxPhone-Installer-macOS-x64.zip",
)
CAPTION_MARKERS = dict(zip(LOCALES, (
    "simulierten", "simulated", "simulées", "simulati", "simulados",
    "gesimuleerde", "simulados", "説明用のサンプル",
), strict=True))
NAV = ("#devices", "#apps", "#install", "#explore", "#tuxnews", "#support",
       "https://spacefun.ch/community")
SUPPORT = (
    "https://www.paypal.com/donate/?hosted_button_id=ZDGRBW8FZWWQS",
    "https://liberapay.com/Lioh/",
    "taler://pay-template/my.taler-ops.ch/instances/liohmoeller/donate",
    "https://kde.org/donate/",
)


def expected_rows(code):
    return [(model, soc, status or PENDING[code]) for model, soc, status in PUBLIC]


def verify_qemu_snippet(source):
    # Check the actual documented command rather than a separate ideal regex.
    # GitHub production marks a vetted preview --latest. Do not select test or
    # draft builds through a list of releases sorted by lexical tag spelling.
    scripts = [body for body in re.findall(r"^\x60{3}bash\n(.*?)^\x60{3}$", source, re.M | re.S)
               if "tag_name" in body]
    assert len(scripts) == 1, "QEMU launcher snippet not found"
    script = scripts[0]
    assert 'repo=LiohMoeller/Tuxphone' in script
    assert 'https://api.github.com/repos/$repo/releases/latest' in script
    assert 'https://github.com/$repo/releases/download/$tag/start-qemu.sh' in script
    assert 'bash "$launcher" "$tag"' in script and '[[ -n "$tag" ]]' in script
    patterns = re.findall(r"sed -nE '([^']+)'", script)
    assert len(patterns) == 1
    for tag, wanted in (
        ("oneplus6-preview-334-1", "oneplus6-preview-334-1"),
        ("oneplus6-preview-1000-12", "oneplus6-preview-1000-12"),
        ("oneplus6-test-334-1", ""), ("oneplus6-preview-334-1-rc", ""),
        ("oneplus6-preview-334", ""), ("unrelated-release", ""),
    ):
        payload = json.dumps({"tag_name": tag}, indent=2) + "\n"
        actual = subprocess.run(["sed", "-nE", patterns[0]], input=payload, text=True,
                                capture_output=True, check=True).stdout.strip()
        assert actual == wanted, f"QEMU preview tag {tag}: got {actual!r}"
    assert subprocess.run(["sed", "-nE", patterns[0]], input='{}\n', text=True,
                          capture_output=True, check=True).stdout == "", "Missing tag must fail"


def verify_readme(source, code):
    table = re.split(r"^## ", source, flags=re.M)[1]
    found = [tuple(cell.strip().strip("`") for cell in row.strip("|").split("|"))
             for row in table.splitlines() if row.startswith("|")][2:]
    assert found == expected_rows(code), f"{code}: public model/SoC/status policy differs: {found}"
    assert f"]({INSTALLER})" in source or f"]({INSTALLER})" in source.replace("\n","")
    for asset in INSTALLER_ASSETS:
        assert INSTALLER + "/download/" + asset in source, (code, asset)
    assert CAPTION_MARKERS[code] in source, f"{code}: simulated installer screenshot disclosure lost"
    assert "6T" in source and "XL" in source, f"{code}: model exclusions missing"
    assert re.search(r"^> \[!WARNING\]", source, re.M), f"{code}: destructive-install warning missing"
    screens = re.findall(r"!\[([^]]+)\]\((docs/installer/[^)]+)\)", source)
    assert len(screens) >= 5 and len({p for _, p in screens}) == len(screens)
    assert all(alt.strip() and p.startswith(f"docs/installer/{code}/") for alt, p in screens)
    verify_qemu_snippet(source)


class Page(HTMLParser):
    def __init__(self, source):
        super().__init__()
        self.ids = []
        self.links = []
        self.nav = []
        self.lang = None
        self.section = None
        self.in_nav = False
        self.current_credit = False
        self.credit = ""
        self.canonical = []
        self.alternate = {}
        self.feed(source)

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if a.get("id"):
            self.ids.append(a["id"])
        if tag == "html":
            self.lang = a.get("lang")
        if tag == "section":
            self.section = a.get("id")
        elif tag == "nav":
            self.in_nav = True
        elif tag == "a" and "href" in a:
            self.links.append((self.section, a["href"]))
            if self.in_nav:
                self.nav.append(a["href"])
        elif tag == "span" and a.get("class") == "brand-credit":
            self.current_credit = True
        elif tag == "link":
            if a.get("rel") == "canonical":
                self.canonical.append(a["href"])
            elif a.get("rel") == "alternate" and "hreflang" in a:
                self.alternate[a["hreflang"]] = a["href"]

    def handle_endtag(self, tag):
        if tag == "section":
            self.section = None
        elif tag == "nav":
            self.in_nav = False
        elif tag == "span":
            self.current_credit = False

    def handle_data(self, data):
        if self.current_credit:
            self.credit += data


def verify_page(source, code):
    p = Page(source)
    assert p.lang == code and p.canonical == [BASE + code + "/"]
    assert p.alternate == {**{lang: BASE + lang + "/" for lang in LOCALES}, "x-default": BASE}
    assert p.credit.strip() == ATTRIBUTION[code]
    assert tuple(p.nav) == NAV, f"{code}: missing, changed or duplicate navigation"
    assert all(target[1:] in p.ids for target in NAV if target.startswith("#"))
    assert len(p.ids) == len(set(p.ids)), f"{code}: duplicate HTML ids"
    for href in SUPPORT:
        assert p.links.count(("support", href)) == 1, (code, href)
    assert p.links.count(("tuxnews", "https://www.patreon.com/tuxnews")) == 1
    assert p.links.count(("kde-connect", "https://tuxos.spacefun.ch/")) == 1
    assert p.links.count(("kde-connect", "https://kdeconnect.kde.org/")) == 1
    assert ("install", INSTALLER) in p.links
    for asset in INSTALLER_ASSETS:
        assert ("install", INSTALLER + "/download/" + asset) in p.links, (code, asset)
    assert (None, "../CREDITS") in p.links and (None, REPO) in p.links
    # Distinguish a public Preview from development on both text and CSS status.
    section = re.search(r'<section id="devices">(.+?)</section>', source, re.S)
    assert section, "Missing device list"
    rows = [(unescape(model), style, unescape(status)) for model, style, status in re.findall(
        r'<li>([^<]+)<span class="([^"]+)">([^<]+)</span></li>', section[1])]
    assert rows == [(model, "preview" if status == "Preview" else "pending", status)
                    for model, _, status in expected_rows(code)], f"{code}: rendered device drift"
    assert CAPTION_MARKERS[code] in source and 'class="programme-caption"' in source
    assert 'class="warning"' in source and "6T" in source and "XL" in source


def reject(verify, value, code, before, after, example):
    assert before in value, f"Negative fixture outdated: {example}"
    try:
        verify(value.replace(before, after, 1), code)
    except AssertionError:
        return
    raise AssertionError("Quality gate accepted negative regression: " + example)


def stable_bytes(path, body):
    # Identical in CI's build/publish path. Ignore only Pandoc's harmless
    # version-dependent alternating row classes when checking from local tools.
    if path.endswith(".html"):
        body = re.sub(rb'<tr class="(?:header|odd|even)">', b"<tr>", body)
    return body


def fingerprint(path, body):
    return sha256(stable_bytes(path, body)).hexdigest()


def build_contract(root, manifest):
    assert tuple(json.loads(Path("website/locales.json").read_text())) == LOCALES
    matrix = {(row.split("\t")[2], row.split("\t")[0], row.split("\t")[1].split(",")[-1])
              for row in Path("devices.tsv").read_text().splitlines()}
    for model, soc, _ in PUBLIC:
        name, codename = model[:-1].split(" (")
        assert (name, soc, codename) in matrix, f"{model}: public table has wrong internal image mapping"
    all_paths = ["index.html", "site.css", "site.js", "CREDITS", "sitemap.xml", "llms.txt"]
    for code in LOCALES:
        readme = Path("README.md" if code == "de" else f"README.{code}.md").read_text()
        verify_readme(readme, code)
        page = root / code / "index.html"
        verify_page(page.read_text(), code)
        all_paths.append(f"{code}/index.html")
        for _, image in re.findall(r"!\[([^]]+)\]\((docs/installer/[^)]+)\)", readme):
            assert (root / image).read_bytes() == Path(image).read_bytes()
            all_paths.append(image)
        print(f"{code}: source and rendered models, URLs, attribution, captions and release launcher passed")
    german = Path("README.md").read_text()
    html = (root / "de/index.html").read_text()
    reject(verify_readme, german, "de", "oneplus6-preview-[0-9]+-[0-9]+",
           "oneplus6-test-[0-9]+-[0-9]+", "outdated QEMU release tag")
    reject(verify_readme, german, "de", "sdm845` | Preview", "sdm845` | Alpha", "supported device downgraded")
    reject(verify_readme, german, "de", "sc7280` | In Entwicklung", "sc7280` | Preview", "unvalidated device promoted")
    reject(verify_readme, german, "de", "sdm670` | Preview", "sdm845` | Preview", "wrong SoC")
    reject(verify_readme, german, "de", "simulierten", "gezeigten", "simulation disclosure deleted")
    reject(verify_page, html, "de", "https://www.patreon.com/tuxnews", "https://www.patreon.com/example", "Patreon target changed")
    reject(verify_page, html, "de", 'href="#apps"', 'href="#missing"', "broken nav")
    reject(verify_page, html, "de", "Von Lioh Möller", "Von jemand anderem", "author lost")
    reject(verify_page, html, "de", INSTALLER + "/download/" + INSTALLER_ASSETS[0],
           INSTALLER + "/download/incorrect.AppImage", "bad installer link")
    reject(verify_page, html, "de", SUPPORT[0], "https://www.paypal.com/donate/?hosted_button_id=WRONG", "wrong donor recipient")
    print("10 representative negative regressions rejected")
    manifest.write_text(json.dumps({p: fingerprint(p, (root / p).read_bytes())
                                    for p in sorted(set(all_paths))}, indent=2) + "\n")


def verify_live(manifest):
    expected = json.loads(manifest.read_text())
    # Cache-bust every public request; a bounded retry handles propagation.
    def check(item):
        path, digest = item
        url = BASE + (path.removesuffix("index.html") if path.endswith("index.html") else path)
        for attempt in range(5):
            try:
                req = Request(url + "?quality=" + str(time.time_ns()),
                              headers={"Cache-Control": "no-cache", "User-Agent": "Tuxphone website quality gate"})
                with urlopen(req, timeout=20) as response:
                    # Root index is JS locale redirect, not a server redirect.
                    data = response.read()
                    assert response.status == 200 and fingerprint(path, data) == digest
                return path
            except Exception:
                if attempt == 4:
                    raise RuntimeError("Current deployment differs from the qualified website: " + path)
                time.sleep(3 * (attempt + 1))
    with ThreadPoolExecutor(max_workers=8) as pool:
        paths = list(pool.map(check, expected.items()))
    print(f"Public parity passed: {len(paths)} exact qualified pages/static assets")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("_site"))
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    if args.live:
        verify_live(args.manifest)
    else:
        build_contract(args.root, args.manifest)
