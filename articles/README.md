# Articles

Each article is one Markdown file here. `scripts/build_articles.py` turns it into
a plain HTML page in the site root (the `output:` line says which file), and the
GitHub Action in `.github/workflows/articles.yml` does that for you on every push.
Never edit the generated HTML: change the Markdown instead.

## Format

```markdown
---
title: Project Truck
kicker: Build log
intro: One line that sits under the title
author: Gregory Kosmacek
output: projecttruck.html
---

Optional opening text. The first paragraph gets a drop cap.

> A quote on its own line becomes a pull quote.

## Entry heading
2026-12-18

Text for this entry. **Bold**, *italics*, [links](https://example.com), lists.

![Alt text describing the photo](5.jpg "Optional caption")
```

- `title` is required. `kicker`, `intro`, `author` and `output` are optional
  (`output` defaults to `<file name>.html`).
- A `## heading` starts a dated entry. A line right under it like `2026-12` or
  `2026-12-18` becomes the date.
- A photo is `![alt](name.jpg "caption")` on a line by itself. The name must match
  the photo's original file name. Alt text is required.

## Photos

Photos go through `scripts/vintage_scan.py`, which writes two sizes
(`name.webp` at 1600px and `name-800.webp` at 800px) into `assets/articles/<slug>/`,
where `<slug>` is the article's file name without `.md`.

- **From a phone / GitHub:** put the photos in `inbox/<slug>/` and push. The Action
  scans them, removes them from `inbox`, and rebuilds the page.
- **On the Mac:** drop the originals in `../gregkosmo.github.io-photos/<slug>/` and run
  `scripts/scan-photos.sh <slug>`, then `scripts/build-articles.sh`.

## Building locally

```
scripts/build-articles.sh              # all articles
scripts/build-articles.sh project-truck
```

Changing `main-unthemed.css`, `main-light.css` or `main.js` changes the version
number in the generated pages, so rebuild after editing them (the Action does too).
