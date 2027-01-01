# OmniCalc website

The website runs OmniCalc's own NovaLang engine in your browser, with
[Pyodide](https://pyodide.org) (Python compiled to WebAssembly). It is the same
interpreter and the same `.nova` files as the desktop app, so the answers are
the same to the last digit. Nothing you type is sent to a server.

This first version is an engine test page, not the finished site.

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
- `test.html`: the engine test page.
- `package.json`, `package-lock.json`: the exact Pyodide release.

The rules (no math outside NovaLang, no arithmetic in these files) are in
`CLAUDE.md`, "Web host".
