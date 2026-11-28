"""Validate the static GitHub Pages site in docs/ before Pages serves it, with no network and no dependencies.

    python3 scripts/check_site.py [--root docs]

Checks, for every docs/**/*.html page:
  1. well-formed HTML: every non-void element is closed in order (html.parser, void and optional-end elements allowed)
  2. relative links resolve: href, src, srcset, poster and CSS url(...) targets exist on disk ("dir/" means dir/index.html,
     "/x" is resolved from the site root, since the site is served at the root of its custom domain)
  3. fragment links resolve: "#id" and "page/#id" point at an element with that id
  4. one <title>, a <html lang>, and alt text on every <img>
  5. judge-facing vocabulary: the same internal-word list scripts/check_submission_readiness.py applies to the README,
     plus local filesystem paths
Also checks the Markdown files at the repo root: relative link and image targets exist.
docs/CNAME must hold exactly one hostname. External http(s) links are not fetched. Exit 1 on any FAIL.
"""

from __future__ import annotations

import argparse
import re
import sys
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from check_submission_readiness import KITCHEN  # noqa: E402  (one word list for README and site)

VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}
# elements whose end tag the HTML spec lets an author omit
OPTIONAL_END = {"li", "dt", "dd", "p", "tr", "td", "th", "thead", "tbody", "tfoot", "option", "optgroup", "colgroup"}
LINK_ATTRS = {"href", "src", "poster", "data"}
# CSS url(...) targets; fragment-only refs (an SVG filter "url(#n)", URL-encoded inside a data: URI as "%23n") are skipped
CSS_URL = re.compile(r"url\(\s*['\"]?(?!#|%23)([^'\")]+)['\"]?\s*\)")
LOCAL_PATH = re.compile(r"/Users/\w|/home/\w+/|C:\\\\Users")
MD_LINK = re.compile(r"!?\[[^\]]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)|(?:src|srcset|href)=\"([^\"]+)\"")
SKIP_SCHEMES = ("http:", "https:", "mailto:", "data:", "tel:", "javascript:")


class Page(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.stack: list[tuple[str, int]] = []
        self.errors: list[str] = []
        self.links: list[tuple[int, str]] = []
        self.ids: set[str] = set()
        self.titles = 0
        self.lang = False
        self.text: list[tuple[int, str]] = []
        self._raw = 0  # inside <script>/<style>

    def handle_starttag(self, tag, attrs):
        line = self.getpos()[0]
        a = dict(attrs)
        if a.get("id"):
            self.ids.add(a["id"])
        if tag == "a" and a.get("name"):
            self.ids.add(a["name"])
        if tag == "html" and a.get("lang"):
            self.lang = True
        if tag == "title":
            self.titles += 1
        if tag == "img" and a.get("alt") is None:
            self.errors.append(f"line {line}: <img src={a.get('src')!r}> has no alt attribute")
        for k, v in attrs:
            if v is None:
                continue
            if k in LINK_ATTRS:
                self.links.append((line, v))
            elif k in ("srcset", "imagesrcset"):
                self.links += [(line, part.strip().split()[0]) for part in v.split(",") if part.strip()]
            elif k == "style":
                self.links += [(line, u) for u in CSS_URL.findall(v)]
            if k in ("alt", "title", "content", "aria-label"):
                self.text.append((line, v))
        if tag in ("script", "style"):
            self._raw += 1
        if tag not in VOID:
            self.stack.append((tag, line))

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in VOID and self.stack and self.stack[-1][0] == tag:
            self.stack.pop()

    def handle_endtag(self, tag):
        line = self.getpos()[0]
        if tag in ("script", "style"):
            self._raw = max(0, self._raw - 1)
        if tag in VOID:
            return
        if not any(t == tag for t, _ in self.stack):
            self.errors.append(f"line {line}: </{tag}> closes nothing")
            return
        while self.stack:
            t, opened = self.stack.pop()
            if t == tag:
                return
            if t not in OPTIONAL_END:
                self.errors.append(f"line {line}: </{tag}> closes <{t}> opened at line {opened} without its end tag")

    def handle_data(self, data):
        line = self.getpos()[0]
        if self._raw:
            self.links += [(line, u) for u in CSS_URL.findall(data)]
        elif data.strip():
            self.text.append((line, data))


def target(page: Path, ref: str, site: Path) -> tuple[Path, str] | None:
    """(file, fragment) a relative reference points at, or None when it is external."""
    if ref.startswith(SKIP_SCHEMES) or ref.startswith("//"):
        return None
    parts = urlsplit(ref)
    path = unquote(parts.path)
    if not path:
        return page, parts.fragment
    base = site if path.startswith("/") else page.parent
    dest = (base / path.lstrip("/")).resolve()
    if path.endswith("/") or dest.is_dir():
        dest = dest / "index.html"
    return dest, parts.fragment


def check_site(site: Path) -> list[str]:
    fails: list[str] = []
    pages = sorted(site.rglob("*.html"))
    if not pages:
        return [f"{site}: no HTML pages found"]
    parsed: dict[Path, Page] = {}
    for p in pages:
        pg = Page()
        pg.feed(p.read_text(encoding="utf-8"))
        pg.close()
        parsed[p.resolve()] = pg
    for p in pages:
        rel, pg = p.relative_to(ROOT), parsed[p.resolve()]
        fails += [f"{rel}: {e}" for e in pg.errors]
        fails += [f"{rel}: <{t}> opened at line {n} is never closed" for t, n in pg.stack if t not in OPTIONAL_END]
        if pg.titles != 1:
            fails.append(f"{rel}: {pg.titles} <title> elements (want 1)")
        if not pg.lang:
            fails.append(f"{rel}: <html> has no lang attribute")
        for line, ref in pg.links:
            hit = target(p, ref, site)
            if hit is None:
                continue
            dest, frag = hit
            if not dest.exists():
                fails.append(
                    f"{rel}:{line}: link {ref!r} -> missing {dest.relative_to(ROOT) if ROOT in dest.parents else dest}"
                )
            elif frag and dest.suffix == ".html":
                other = parsed.get(dest)
                if other is not None and frag not in other.ids:
                    fails.append(f"{rel}:{line}: link {ref!r} -> no element with id {frag!r}")
        for line, text in pg.text:
            for pat, label in KITCHEN:
                if m := pat.search(text):
                    fails.append(f"{rel}:{line}: {label} {m.group(0)!r}")
            if m := LOCAL_PATH.search(text):
                fails.append(f"{rel}:{line}: local filesystem path {m.group(0)!r}")
        raw = p.read_text(encoding="utf-8")
        if m := LOCAL_PATH.search(raw):
            fails.append(f"{rel}: local filesystem path {m.group(0)!r} in the page source")
    cname = site / "CNAME"
    if cname.exists():
        lines = [x.strip() for x in cname.read_text().splitlines() if x.strip()]
        if len(lines) != 1 or not re.fullmatch(
            r"[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+", lines[0]
        ):
            fails.append(f"{cname.relative_to(ROOT)}: want exactly one lowercase hostname, got {lines!r}")
    return fails


def check_markdown() -> list[str]:
    fails: list[str] = []
    for md in sorted(ROOT.glob("*.md")):
        fenced = False
        for n, line in enumerate(md.read_text(encoding="utf-8").splitlines(), 1):
            if line.lstrip().startswith(("```", "~~~")):
                fenced = not fenced
                continue
            if fenced:
                continue
            for m in MD_LINK.finditer(line):
                for ref in (m.group(1) or m.group(2) or "").split(","):
                    ref = ref.strip().split(" ")[0]
                    if not ref or ref.startswith(SKIP_SCHEMES) or ref.startswith("#"):
                        continue
                    path = unquote(urlsplit(ref).path)
                    if path and not (ROOT / path).exists():
                        fails.append(f"{md.name}:{n}: link {ref!r} -> missing file")
    return fails


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", default="docs", help="site directory, relative to the repo root (default: docs)")
    a = ap.parse_args(argv)
    site = (ROOT / a.root).resolve()
    pages = sorted(site.rglob("*.html"))
    fails = check_site(site) + check_markdown()
    for f in fails:
        print(f"FAIL  {f}")
    print(f"site check: {len(fails)} fail · {len(pages)} pages · {len(list(ROOT.glob('*.md')))} root Markdown files")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
