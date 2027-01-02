# OmniCalc website

The website runs OmniCalc's own NovaLang engine in your browser, with
[Pyodide](https://pyodide.org) (Python compiled to WebAssembly). It is the same
interpreter and the same `.nova` files as the desktop app, so the answers are
the same to the last digit. Nothing you type is sent to a server.

The site is published from the `gh-pages` branch at
https://ussdaedalus43821-cloud.github.io/OmniCalc/ after every merge to
`main` (`.github/workflows/pages.yml`), but only if the build passes the
desktop-vs-browser parity check first.

## Turning the site on (once)

GitHub only serves the site after this one-time setting. Do it after the
first merge that includes the publishing workflow, once the "pages" run on the
Actions tab has finished:

1. Open the OmniCalc repository on github.com.
2. Tap **Settings** (the gear near the top), then **Pages** in the left menu.
3. Under **Build and deployment**, set **Source** to **Deploy from a branch**.
4. Under **Branch**, pick **gh-pages** and **/ (root)**, then tap **Save**.
5. After a minute or two the page shows the site's address.

## Try it on your own computer

You need Python 3 and Node.js 18 or newer. From the repo's main folder:

```
git submodule update --init
cd web && npm ci && cd ..
python3 tools/build_web.py
python3 -m http.server --directory web/dist 8000
```

Then open http://localhost:8000/test.html, pick a screen and press Calculate.
The first start takes a few seconds while the engine loads.

## Check that it matches the desktop app

```
python3 tests/web/make_reference.py /tmp/reference.json
node tests/web/parity_test.mjs web/dist /tmp/reference.json
```

It ends with `PARITY_OK` when every answer is identical. GitHub runs the same
check on every pull request ("Browser engine parity").

## What's in here

- `engine/engine-core.js`: checks the engine files against the build's
  fingerprints, loads them into Pyodide and calls the desktop's `app.calculate`.
- `engine/worker.js`: runs the engine in the background so the page never freezes.
- `engine/client.js`: what a page uses to talk to the worker.
- `site.json`: the site's name (DaedCalc), tagline and links. Change the name only here.
- `calculators.json`: every category, calculator and project page. The home page,
  category pages, search and sitemap are built from it.
- `pages/`: the shared calculator page template, the project page template, the home,
  category and guarantees pages, and `partials/` (head, header, footer).
- `site.css`: the site's styles (phone first, light and dark mode).
- `site.js`: the light and dark switch and the search box.
- `engine/page.js`: a calculator page's controller.
- `test.html`: the engine test page.
- `package.json`, `package-lock.json`: the exact Pyodide release.

The rules (no math outside NovaLang, no arithmetic in these files) are in
`CLAUDE.md`, "Web host".
