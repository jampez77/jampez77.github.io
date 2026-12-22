"""Build the portfolio for the configured GitHub Pages host (Python 3.9+).

Edit the five pages in portfolio/ and use https://jampez.uk for site metadata.
To preview the same output as GitHub Pages from the root of the repository:

    python3 .github/scripts/portfolio_pages.py https://jampez77.github.io preview
    python3 -m http.server 8080 --bind 127.0.0.1 --directory preview

Use a fresh output directory for each build. GitProfile stays available in Git
for rollback. Run the main branch deployment again after a domain change.
"""
import json
import re
import shutil
import sys
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlsplit
import xml.etree.ElementTree as ET

SOURCE = Path(__file__).resolve().parents[2] / "portfolio"
ROUTES = ("/", "/about/", "/contact/", "/privacy/", "/work/")
HOSTS = {"jampez.uk", "www.jampez.uk", "jampez77.github.io"}


class Page(HTMLParser):
    def __init__(self, path):
        super().__init__()
        self.hrefs = []
        self.ids = set()
        self.canonical = []
        self.robots = ""
        self.text = path.read_text(encoding="utf-8")
        self.feed(self.text)
        self.close()

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if "id" in a:
            assert a["id"] not in self.ids, a["id"]
            self.ids.add(a["id"])
        if tag == "link" and a.get("rel") == "canonical":
            self.canonical.append(a["href"])
        if tag == "meta" and a.get("name") == "robots":
            self.robots = a.get("content", "")
        if tag == "script":
            assert a.get("type") == "application/ld+json" and "src" not in a
        self.hrefs.extend(a[k] for k in ("href", "src") if a.get(k))


def build(endpoint, target):
    u = urlsplit(endpoint)
    if u.scheme not in {"https", "http"} or u.netloc not in HOSTS or u.path not in {"", "/"} or u.query or u.fragment:
        raise ValueError("Expected the GitHub user site or a jampez.uk domain at the root")
    origin = "https://" + u.netloc
    if target.exists() or SOURCE in target.parents:
        raise ValueError("Choose a new output directory outside portfolio")
    if any(f.is_symlink() for f in SOURCE.rglob("*")):
        raise ValueError("Unexpected symlink in portfolio")
    shutil.copytree(SOURCE, target)
    for f in target.rglob("*.html"):
        html = f.read_text(encoding="utf-8").replace("https://jampez.uk", origin)
        f.write_text(html, encoding="utf-8")
    (target / "robots.txt").write_text(f"User-agent: *\nAllow: /\nSitemap: {origin}/sitemap.xml\n")
    sitemap = ET.Element("urlset", xmlns="http://www.sitemaps.org/schemas/sitemap/0.9")
    for path in ROUTES:
        ET.SubElement(ET.SubElement(sitemap, "url"), "loc").text = origin + path
    ET.indent(sitemap)
    ET.ElementTree(sitemap).write(target / "sitemap.xml", encoding="utf-8", xml_declaration=True)

    # Retired pages only forward to the current work section.
    for slug in ("", "android-app-rescue", "flutter-app-rescue", "mobile-app-audit",
                 "ai-consulting-for-small-business", "vibe-coded-app-rescue"):
        folder = target / "services" / slug
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "index.html").write_text(
            '<!doctype html>\n<html lang="en-GB"><head><meta charset="utf-8">'
            '<meta name="robots" content="noindex">\n'
            '<meta http-equiv="refresh" content="0;url=/work/">'
            f'<link rel="canonical" href="{origin}/work/">\n'
            '<title>Work | Jamie Nandhra-Pezone</title></head>'
            '<body><a href="/work/">View my work</a></body></html>\n',
            encoding="utf-8",
        )

    # The previous Vite PWA registered /sw.js. Retire only that registration.
    # The portfolio itself does not install a service worker.
    (target / "sw.js").write_text(
        'self.addEventListener("install", e => e.waitUntil(self.skipWaiting()));\n'
        'self.addEventListener("activate", e => e.waitUntil(self.registration.unregister()));\n',
        encoding="utf-8",
    )
    # Preserve old public image URLs used by links outside this site.
    public = SOURCE.parent / "public"
    if public.is_dir() and not public.is_symlink():
        for f in public.rglob("*"):
            if f.is_file() and f.suffix.lower() in {".ico", ".png", ".jpg", ".jpeg", ".webp"}:
                dest = target / f.relative_to(public)
                if not dest.exists() and public.resolve() in f.resolve().parents:
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(f, dest)
    pages = {p: Page(target / p.lstrip("/") / "index.html") for p in ROUTES}
    for path, page in pages.items():
        assert page.canonical == [origin + path], path
        assert "noindex" not in page.robots and "nofollow" not in page.robots
        assert "chatgpt.site" not in page.text and "__VINEXT" not in page.text
        for script in re.findall(r'<script type="application/ld\+json">(.*?)</script>', page.text, re.S):
            json.loads(script)
        for href in page.hrefs:
            link = urlsplit(urljoin(origin + path, href))
            if link.netloc != u.netloc:
                assert link.scheme == "https", href
                continue
            if link.path in pages:
                assert not link.fragment or link.fragment in pages[link.path].ids, href
            else:
                assert (target / link.path.lstrip("/")).is_file(), href
    assert "GoShorty" in pages["/work/"].text
    assert "goshorty" in pages["/work/"].ids
    assert "projects" in pages["/work/"].ids
    assert (target / "404.html").is_file()
    redirects = list((target / "services").rglob("index.html"))
    assert len(redirects) == 6
    for redirect in redirects:
        page = Page(redirect)
        assert 'content="0;url=/work/"' in page.text and "/work/" in page.hrefs
        assert page.canonical == [origin + "/work/"] and "noindex" in page.robots
    for css in target.rglob("*.css"):
        css_text = re.sub(r"/\*.*?\*/", "", css.read_text(), flags=re.S)
        for url in re.findall(r'url\(([^)]+)\)', css_text):
            url = url.strip(chr(34) + chr(39))
            if url.startswith("data:"):
                continue
            assert (target / url.lstrip("/") if url.startswith("/") else css.parent / url).is_file(), url
    sitemap = ET.parse(target / "sitemap.xml")
    assert {e.text for e in sitemap.iter("{http://www.sitemaps.org/schemas/sitemap/0.9}loc")} == {origin + r for r in ROUTES}
    assert origin + "/sitemap.xml" in (target / "robots.txt").read_text()
    print(f"Checked {len(pages)} portfolio pages at {origin}. Output in {target}")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit("Usage: portfolio_pages.py ORIGIN NEW_OUTPUT_DIRECTORY")
    build(sys.argv[1], Path(sys.argv[2]).resolve())
