#!/usr/bin/env python3
"""Build the browser engine into web/dist/ (a static folder any web server can serve).

    python3 tools/build_web.py [--out web/dist] [--pyodide local|cdn]

What goes in:
  - the calculator pages (web_render.PAGES, from web/pages/), each with its
    form and example answer already filled in by src/host/web_render.py on
    this machine's CPython, plus web/pages/index.html, web/site.css, the
    engine test page web/test.html and web/engine/*.js;
  - bundle/: the desktop app's own calculation files, copied byte for byte
    from the repo - src/host/{__init__,app,nova_runtime,web_bridge,web_render}.py, every
    src/**/*.nova, src/math/units.json, and from the pinned submodule
    vendor/Nova_Lang/novalang.py plus the three tools/ files its type gate
    loads at runtime (nova-typecheck.py, nova_ast.py, nova_scope.py);
  - manifest.json: every bundle file with its SHA-256, size and the pinned
    NovaLang version and commit. The engine refuses to start if any file is
    missing, extra or changed (web/engine/engine-core.js);
  - config.json: the pinned Pyodide release (from web/package.json) and
    where to load it from;
  - pyodide/ (with --pyodide local, the default): the Pyodide runtime files
    from web/node_modules/pyodide, so the site needs no outside server.
    Run `npm ci` in web/ first. --pyodide cdn loads the same release from
    jsDelivr instead.

No .nova file is copied anywhere else or changed: the bundle IS the repo's
files, so the browser runs exactly what the desktop app runs.

To try it on your own computer:
    cd web && npm ci && cd ..
    python3 tools/build_web.py
    python3 -m http.server --directory web/dist 8000
then open http://localhost:8000/ (or /mortgage.html, or the engine test page /test.html)
"""

import argparse
import hashlib
import json
import os
import shutil
import sys

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO_ROOT)

from src.host import app, nova_runtime, web_render  # noqa: E402

WEB_DIR = os.path.join(REPO_ROOT, "web")
HOST_FILES = ["__init__.py", "app.py", "nova_runtime.py", "web_bridge.py", "web_render.py"]
# novalang.py's type gate loads tools/nova-typecheck.py by path
# (novalang.py load_tool), and that imports nova_ast and nova_scope.
NOVA_FILES = ["novalang.py", "tools/nova-typecheck.py", "tools/nova_ast.py", "tools/nova_scope.py"]
# What pyodide.js loads at startup (Pyodide 0.28).
PYODIDE_FILES = ["pyodide.js", "pyodide.asm.js", "pyodide.asm.wasm", "python_stdlib.zip", "pyodide-lock.json"]
PAGE_FILES = ["test.html", "site.css", "engine/engine-core.js", "engine/worker.js", "engine/client.js", "engine/page.js"]
FORM_MARK = "<!-- omnicalc:form -->"
ANSWER_MARK = "<!-- omnicalc:answer -->"
RESULT_MARK = "<!-- omnicalc:result -->"


def pinned_pyodide_version():
    with open(os.path.join(WEB_DIR, "package.json"), encoding="utf-8") as handle:
        return json.load(handle)["devDependencies"]["pyodide"]


def render_page(template_path, screen_key):
    """A calculator page with its form and its example answer filled in, by
    the same renderer the browser runs (src/host/web_render.py) on the same
    engine (app.calculate on the desktop's example inputs)."""
    with open(template_path, encoding="utf-8") as handle:
        template = handle.read()
    for mark in (FORM_MARK, ANSWER_MARK, RESULT_MARK):
        if template.count(mark) != 1:
            raise SystemExit("{} needs exactly one {}".format(template_path, mark))
    inputs = app.default_inputs(screen_key)
    result = app.calculate(screen_key, *inputs)
    rendered = web_render.render_result(screen_key, result, app.self_check(screen_key, inputs, result), inputs)
    page = template.replace(FORM_MARK, web_render.render_form(screen_key))
    page = page.replace(ANSWER_MARK, rendered["answer"])
    return page.replace(RESULT_MARK, rendered["details"])


def bundle_paths():
    """Repo-relative paths of every engine file, sorted."""
    paths = ["src/host/" + name for name in HOST_FILES]
    paths.append("src/math/units.json")
    for directory, _, names in os.walk(os.path.join(REPO_ROOT, "src")):
        for name in names:
            if name.endswith(".nova"):
                paths.append(os.path.relpath(os.path.join(directory, name), REPO_ROOT).replace(os.sep, "/"))
    paths.extend("vendor/Nova_Lang/" + name for name in NOVA_FILES)
    return sorted(paths)


def sha256_of(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        digest.update(handle.read())
    return digest.hexdigest()


def copy(source, target):
    os.makedirs(os.path.dirname(target), exist_ok=True)
    shutil.copyfile(source, target)


def build(out_dir, pyodide_mode):
    version = nova_runtime.assert_pinned()
    pyodide_version = pinned_pyodide_version()

    if pyodide_mode == "local":
        runtime_dir = os.path.join(WEB_DIR, "node_modules", "pyodide")
        package_file = os.path.join(runtime_dir, "package.json")
        if not os.path.isfile(package_file):
            raise SystemExit("web/node_modules/pyodide is missing: run `npm ci` in web/ first, or pass --pyodide cdn")
        with open(package_file, encoding="utf-8") as handle:
            installed = json.load(handle)["version"]
        if installed != pyodide_version:
            raise SystemExit("web/node_modules has Pyodide {}, but web/package.json pins {}: run `npm ci` in web/".format(installed, pyodide_version))
        index_url = "../pyodide/"
    else:
        index_url = "https://cdn.jsdelivr.net/pyodide/v{}/full/".format(pyodide_version)

    if os.path.isdir(out_dir):
        # Only ever replace an earlier build (or an empty folder), never
        # some other folder passed by mistake.
        if os.listdir(out_dir) and not os.path.isfile(os.path.join(out_dir, "manifest.json")):
            raise SystemExit("{} is not empty and is not an earlier build (no manifest.json): choose another --out".format(out_dir))
        shutil.rmtree(out_dir)
    os.makedirs(out_dir)

    for name in PAGE_FILES:
        copy(os.path.join(WEB_DIR, name), os.path.join(out_dir, name))
    copy(os.path.join(WEB_DIR, "pages", "index.html"), os.path.join(out_dir, "index.html"))
    for screen_key, page_name in sorted(web_render.PAGES.items()):
        with open(os.path.join(out_dir, page_name), "w", encoding="utf-8") as handle:
            handle.write(render_page(os.path.join(WEB_DIR, "pages", page_name), screen_key))
    if pyodide_mode == "local":
        for name in PYODIDE_FILES:
            copy(os.path.join(runtime_dir, name), os.path.join(out_dir, "pyodide", name))

    files = []
    for path in bundle_paths():
        source = os.path.join(REPO_ROOT, path)
        copy(source, os.path.join(out_dir, "bundle", path))
        files.append({"path": path, "sha256": sha256_of(source), "bytes": os.path.getsize(source)})

    manifest = {
        "novalang_version": version,
        "novalang_commit": nova_runtime.PINNED_COMMIT,
        "files": files,
    }
    config = {"pyodide_version": pyodide_version, "pyodide_index_url": index_url, "pages": web_render.PAGES}
    # GitHub Pages runs Jekyll unless this file exists, and Jekyll drops
    # files whose names start with "_" (like bundle/src/host/__init__.py).
    with open(os.path.join(out_dir, ".nojekyll"), "w", encoding="utf-8") as handle:
        handle.write("")
    with open(os.path.join(out_dir, "manifest.json"), "w", encoding="utf-8") as handle:
        json.dump(manifest, handle, indent=1)
        handle.write("\n")
    with open(os.path.join(out_dir, "config.json"), "w", encoding="utf-8") as handle:
        json.dump(config, handle, indent=1)
        handle.write("\n")
    return manifest, config


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", default=os.path.join(WEB_DIR, "dist"), help="output folder (default web/dist; it is replaced)")
    parser.add_argument("--pyodide", choices=["local", "cdn"], default="local",
                        help="serve Pyodide from the build (local, default) or from jsDelivr (cdn)")
    options = parser.parse_args(argv)
    manifest, config = build(os.path.abspath(options.out), options.pyodide)
    print("Built {}: NovaLang {} ({} engine files), Pyodide {} from {}".format(
        os.path.relpath(os.path.abspath(options.out), REPO_ROOT), manifest["novalang_version"],
        len(manifest["files"]), config["pyodide_version"], config["pyodide_index_url"]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
