#!/usr/bin/env python3
"""Turn articles/*.md into plain HTML pages in the site root.

Each article is a Markdown file (see articles/README.md for the format). The
generated page is committed, so the published site stays static files.

    python scripts/build_articles.py            # build every article
    python scripts/build_articles.py project-truck

Needs: pip install markdown pillow
"""
import hashlib
import html
import re
import sys
from datetime import date
from pathlib import Path

import markdown
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
ARTICLES = ROOT / "articles"
# What width a photo is shown at, so the browser can pick the 800px or 1600px scan.
# Keep in step with .article (44rem = 704px) and .fig-left/.fig-right (46%) in main-unthemed.css.
SIZES = {
    "wide": "(min-width: 704px) 704px, 100vw",
    "side": "(min-width: 600px) 324px, 100vw",
}
LAYOUTS = {"left", "right", "wide", "full"}

TEMPLATE = """<!DOCTYPE html>
<!-- Generated from articles/@@SLUG@@.md by scripts/build_articles.py. Edit the Markdown, not this file. -->
<html lang="en" id="html">

<head id="head">
    <meta charset="utf-8">
    <meta http-equiv="X-UA-Compatible" content="IE=edge">
    <meta name="viewport" content="width=device-width, initial-scale=1">

    <meta name="theme-color" content="#faf7f7" media="(prefers-color-scheme: light)" />
    <meta name="theme-color" content="#1d1c1c" media="(prefers-color-scheme: dark)" />
    <meta name="Description" content="@@DESCRIPTION@@" />
    <title>@@TITLE@@</title>

    <link rel="stylesheet" type="text/css" media="screen" href="main-unthemed.css?ver=@@CSS_VER@@">
    <link id="stylesheet" rel="stylesheet" type="text/css" media="screen" href="main-light.css?ver=@@LIGHT_VER@@">
    <script src="main.js?ver=@@JS_VER@@"></script>
    <link rel="manifest" href="manifest.json?ver=1">
    <link rel="icon" type="image/x-icon" href="./assets/images/logo_lg.png?ver=1">
    <link rel="apple-touch-icon" sizes="640x400" href="./assets/images/logo_lg.png?ver=1">
    <link rel="icon" type="image/png" sizes="640x400" href="./assets/images/logo_lg.png?ver=1">

    <noscript>
        <style type="text/css">
            #no-javascript-hidden-radio:checked~#no-javascript-modal,
            .javascript-needed {
                display: none;
            }
        </style>
    </noscript>
</head>

<body>
    <noscript>
        <input type="radio" class="hidden" id="no-javascript-hidden-radio" />
        <div class="modal shown" id="no-javascript-modal">
            <div class="dialog">
                <h2 class="centered">Hi! Thank you for checking out my website.</h2>
                <p class="centered">
                    In order to take advantage of all the features while you're here, it is recommended you enable
                    JavaScript.<br>
                </p>

                <div class="footer">
                    <button id="no-javascript-close-button">
                        <label for="no-javascript-hidden-radio">Close this message</label>
                    </button>
                </div>
            </div>
        </div>
    </noscript>

    <header class="top-bar">
        <a href="/">Home</a>
        <button id="theme-toggle" class="javascript-needed" type="button" onclick="toggleTheme()">Dark</button>
    </header>
    <div class="main">
        <article class="article">
@@HEADER@@
@@BODY@@
        </article>
    </div>

    <footer>
        <div class="centered">
            <p>Gregory Kosmacek &copy; 1997. All rights reserved.</p>
        </div>
    </footer>
</body>

</html>
"""


def file_ver(name):
    """Short content hash, so browsers fetch a stylesheet or script again when it changes."""
    return hashlib.md5((ROOT / name).read_bytes()).hexdigest()[:8]


def parse(path):
    text = path.read_text(encoding="utf-8")
    m = re.match(r"---\s*\n(.*?)\n---\s*\n?(.*)", text, re.S)
    if not m:
        raise ValueError("needs a front matter block (--- ... ---) with at least a title")
    meta = {}
    for line in m.group(1).splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            meta[k.strip().lower()] = v.strip()
    if not meta.get("title"):
        raise ValueError("front matter needs a title")
    return meta, m.group(2)


def nice_date(s):
    parts = [int(p) for p in s.split("-")]
    month = date(parts[0], parts[1], 1).strftime("%B")
    if len(parts) == 2:
        return f"{month} {parts[0]}"
    return f"{month} {parts[2]}, {parts[0]}"


DATE_LINE = re.compile(r"^\d{4}-\d{2}(-\d{2})?$")
IMAGE_LINE = re.compile(r'^!\[(.*?)\]\(\s*(\S+?)(?:\s+"(.*)")?\s*\)\s*$')


def figure(slug, alt, name, caption, problems, layout):
    stem = Path(name).stem
    base = ROOT / "assets" / "articles" / slug
    big, small = base / f"{stem}.webp", base / f"{stem}-800.webp"
    if not big.exists() or not small.exists():
        problems.append(f"{name}: no scan in assets/articles/{slug}/ (expected {stem}.webp and {stem}-800.webp)")
        return ""
    if not alt:
        problems.append(f"{name}: add alt text, the text in the square brackets")
    with Image.open(big) as im:
        w, h = im.size
    src = f"assets/articles/{slug}/{stem}"
    side = layout in ("left", "right")
    out = [
        f'<figure class="fig-{layout}">' if side else "<figure>",
        f'    <img src="{src}.webp" srcset="{src}-800.webp 800w, {src}.webp 1600w" sizes="{SIZES["side" if side else "wide"]}"',
        f'        width="{w}" height="{h}" loading="lazy" alt="{html.escape(alt, quote=True)}" />',
    ]
    if caption:
        out.append(f"    <figcaption>{html.escape(caption)}</figcaption>")
    out.append("</figure>")
    return "\n".join(out)


def render_section(slug, md_text, problems, state):
    """Markdown for one entry -> HTML. Figures are written as ![alt](photo.jpg "caption"),
    optionally ![alt](photo.jpg#left), #right or #wide. Without one, photos alternate
    right, left, right... down the article (state["next"] remembers where we are)."""
    blocks = []
    buf = []

    def flush():
        if buf:
            blocks.append(("md", "\n".join(buf)))
            buf.clear()

    for line in md_text.splitlines():
        m = IMAGE_LINE.match(line.strip())
        if m:
            flush()
            name, _, layout = m.group(2).partition("#")
            if layout == "full":
                layout = "wide"
            if layout and layout not in LAYOUTS:
                problems.append(f"{name}: unknown layout #{layout} (use #left, #right or #wide)")
                layout = ""
            if not layout:
                layout = state["next"]
                state["next"] = "left" if layout == "right" else "right"
            blocks.append(("html", figure(slug, m.group(1), name, m.group(3), problems, layout)))
        else:
            buf.append(line)
    flush()
    parts = []
    for kind, text in blocks:
        parts.append(markdown.markdown(text, extensions=["sane_lists"]) if kind == "md" else text)
    return "\n".join(p for p in parts if p.strip())


def indent(text, n):
    pad = " " * n
    return "\n".join(pad + line if line.strip() else line for line in text.splitlines())


def build(path):
    slug = path.stem
    meta, body = parse(path)
    problems = []

    # intro text before the first "## " heading, then one section per heading
    chunks = re.split(r"(?m)^## +(.+?) *$", body)
    sections = [(None, chunks[0])]
    for i in range(1, len(chunks), 2):
        sections.append((chunks[i].strip(), chunks[i + 1]))

    rendered = []
    state = {"next": "right"}
    first_text = True
    for heading, text in sections:
        lines = text.strip("\n").splitlines()
        when = None
        if heading is not None and lines and DATE_LINE.match(lines[0].strip()):
            when = lines.pop(0).strip()
        inner = render_section(slug, "\n".join(lines), problems, state)
        # the first paragraph of the article gets a drop cap
        if first_text and inner.startswith("<p>"):
            inner = '<p class="lead">' + inner[3:]
        if inner:
            first_text = False
        if heading is None:
            if inner:
                rendered.append(indent(inner, 12))
            continue
        head = [f"<h2>{html.escape(heading)}</h2>"]
        if when:
            head.append(f'<time datetime="{when}">{nice_date(when)}</time>')
        rendered.append(
            '            <section class="entry">\n'
            + indent("\n".join(head), 16)
            + ("\n\n" + indent(inner, 16) if inner else "")
            + "\n            </section>"
        )

    header = []
    if meta.get("kicker"):
        header.append(f'<p class="kicker">{html.escape(meta["kicker"])}</p>')
    header.append(f'<h1>{html.escape(meta["title"])}</h1>')
    if meta.get("intro"):
        header.append(f'<p class="intro">{html.escape(meta["intro"])}</p>')
    if meta.get("author"):
        header.append(f'<p class="byline">By {html.escape(meta["author"])}</p>')

    if problems:
        raise ValueError("\n  ".join(problems))

    page = TEMPLATE
    for token, value in {
        "@@SLUG@@": slug,
        "@@TITLE@@": html.escape(meta["title"]),
        "@@DESCRIPTION@@": html.escape(meta.get("intro") or meta["title"], quote=True),
        "@@CSS_VER@@": file_ver("main-unthemed.css"),
        "@@LIGHT_VER@@": file_ver("main-light.css"),
        "@@JS_VER@@": file_ver("main.js"),
        "@@HEADER@@": indent("\n".join(header), 12),
        "@@BODY@@": "\n\n".join(rendered),
    }.items():
        page = page.replace(token, value)

    out = ROOT / meta.get("output", f"{slug}.html")
    old = out.read_text(encoding="utf-8") if out.exists() else None
    if old != page:
        out.write_text(page, encoding="utf-8")
    return out.name, old != page


def main():
    wanted = set(sys.argv[1:])
    files = sorted(ARTICLES.glob("*.md"))
    files = [f for f in files if f.stem != "README" and (not wanted or f.stem in wanted)]
    failed = False
    for f in files:
        try:
            name, changed = build(f)
            print(f"{'built  ' if changed else 'same   '} {f.name} -> {name}")
        except Exception as e:  # keep going so one bad article doesn't hide the others
            failed = True
            print(f"FAILED {f.name}:\n  {e}", file=sys.stderr)
    if not files:
        print("no articles found")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
