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
- Layout: photos alternate right, left, right... with the text flowing around them (on
  phones they are full width). To choose, add `#left`, `#right` or `#wide` (full column
  width, text does not wrap) to the name: `![alt](name.jpg#wide "caption")`. The admin
  page has a Layout menu for each photo. Put a photo right after the paragraph it
  belongs with: the text beside it is whatever follows.

## Writing from a phone: admin.html

`https://gregorykosmacek.com/admin.html` (not linked from anywhere) is a phone-friendly
editor. It writes straight to this repo through the GitHub API, so it only works with a token.

One-time setup, on the phone:

1. Open <https://github.com/settings/personal-access-tokens/new> and create a
   fine-grained token. Repository access: only this repo. Permissions: **Contents:
   Read and write**, and optionally **Actions: Read-only** (lets the page show build
   progress). Set an expiry date.
2. Open the admin page, paste the token, tap Sign in. It stays in that browser only.
   Adding the site to your Home Screen stops Safari from clearing it after a week of
   not visiting.

Then: pick an article (or New article), write, tap **Add photos** (they are shrunk to
2000px on the phone first), give each photo alt text and tap **Insert**, then **Save**.
Saving makes one commit with the text and the new photos; the Action does the rest.
Unsaved text is kept in the browser if the tab reloads.

Not in the admin page: deleting or renaming articles (do that in git), and changing
an article's file name after it is created.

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
