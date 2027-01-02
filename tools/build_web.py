#!/usr/bin/env python3
"""Build the browser engine into web/dist/ (a static folder any web server can serve).

    python3 tools/build_web.py [--out web/dist] [--pyodide local|cdn]

What goes in:
  - the site's pages, built from web/calculators.json (every calculator and
    category) and web/site.json (the site's name and links, in one place):
    the home page with search, a page per category, a page per calculator at
    /<slug>/ with its form and example answer already filled in by
    src/host/web_render.py on this machine's CPython, the "what it
    guarantees" page, search-index.json, sitemap.xml, and a forwarding page
    at each calculator's old address (mortgage.html -> mortgage/). The
    templates are web/pages/*.html with web/pages/partials/ for the head,
    header and footer every page shares; plus web/site.css, web/site.js, the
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
import html
import json
import os
import re
import shutil
import sys
from urllib.parse import urlencode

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
PAGE_FILES = ["test.html", "site.css", "site.js", "engine/engine-core.js", "engine/worker.js", "engine/client.js", "engine/page.js"]
FORM_MARK = "<!-- omnicalc:form -->"
ANSWER_MARK = "<!-- omnicalc:answer -->"
RESULT_MARK = "<!-- omnicalc:result -->"
PAGES_DIR = os.path.join(WEB_DIR, "pages")
CALCULATOR_FIELDS = ["slug", "screen", "category", "name", "title", "description", "blurb", "intro", "keywords"]


def load_json(name):
    with open(os.path.join(WEB_DIR, name), encoding="utf-8") as handle:
        return json.load(handle)


def site_settings():
    return load_json("site.json")


def catalog():
    """web/calculators.json, checked: every calculator names a real screen
    and category, with a unique address."""
    data = load_json("calculators.json")
    slugs = [category["slug"] for category in data["categories"]]
    if len(set(slugs)) != len(slugs):
        raise SystemExit("calculators.json: a category slug is used twice")
    seen = set(slugs) | {"category", "guarantees", "engine", "bundle", "pyodide"}
    for calculator in data["calculators"]:
        missing = [field for field in CALCULATOR_FIELDS if field not in calculator]
        if missing:
            raise SystemExit("calculators.json: {} is missing {}".format(calculator.get("slug"), ", ".join(missing)))
        if calculator["slug"] in seen:
            raise SystemExit("calculators.json: the address /{}/ is used twice".format(calculator["slug"]))
        seen.add(calculator["slug"])
        if calculator["category"] not in slugs:
            raise SystemExit("calculators.json: {} has an unknown category {}".format(calculator["slug"], calculator["category"]))
        if calculator["screen"] not in app.SCREENS_BY_KEY:
            raise SystemExit("calculators.json: {} uses an unknown screen {}".format(calculator["slug"], calculator["screen"]))
    for project in data.get("projects", []):
        for field in ("slug", "project", "category", "name", "title", "description", "intro", "blurb", "keywords"):
            if field not in project:
                raise SystemExit("calculators.json: project {} has no {}".format(project.get("slug", "?"), field))
        if project["slug"] in seen:
            raise SystemExit("calculators.json: {} is listed twice".format(project["slug"]))
        seen.add(project["slug"])
        if project["category"] not in slugs:
            raise SystemExit("calculators.json: {} has an unknown category {}".format(project["slug"], project["category"]))
        if project["project"] not in app.PROJECTS_BY_KEY:
            raise SystemExit("calculators.json: {} uses an unknown project {}".format(project["slug"], project["project"]))
    return data


def listed(data):
    """Calculators and the project pages that aren't previews: what the home
    page, category pages, search and the sitemap show. A preview project is
    built (for testing) but not linked, searched or indexed."""
    return data["calculators"] + [project for project in data.get("projects", []) if not project.get("preview")]


def project_pages():
    """project key -> built page path, as web_render.PROJECT_PAGES must list them."""
    return {project["project"]: project["slug"] + "/index.html" for project in catalog().get("projects", [])}


def calculator_pages():
    """screen key -> built page path, as web_render.PAGES must list them."""
    return {calculator["screen"]: calculator["slug"] + "/index.html" for calculator in catalog()["calculators"]}


def esc(text):
    return html.escape(str(text), quote=True)


def partial(name):
    with open(os.path.join(PAGES_DIR, "partials", name), encoding="utf-8") as handle:
        return handle.read()


def fill(template, values):
    """The shared head, header and footer, then every {{name}}, escaped."""
    for mark, name in (("<!-- omnicalc:head -->", "head.html"), ("<!-- omnicalc:header -->", "header.html"),
                       ("<!-- omnicalc:footer -->", "footer.html")):
        template = template.replace(mark, partial(name).rstrip("\n"))
    for key, value in values.items():
        template = template.replace("{{" + key + "}}", esc(value))
    if "{{" in template:
        start = template.index("{{")
        raise SystemExit("a page has an unfilled {}".format(template[start:template.index("}}", start) + 2]))
    return template


def base_values(root):
    site = site_settings()
    return {"root": root, "brand": site["name"], "brand_initial": site["name"][:1], "tagline": site["tagline"],
            "home_title": site["home_title"], "home_intro": site["home_intro"],
            "suggest_url": site["suggest_url"] + "?" + urlencode({
                "title": "Calculator suggestion: ",
                "body": "Which calculator would you like to see, and what would you use it for?\n\n"
                        "(Nothing is sent until you submit this issue.)"})}


def read_template(name):
    with open(os.path.join(PAGES_DIR, name), encoding="utf-8") as handle:
        return handle.read()


def tile(calculator, root):
    return "<li><a class=\"tile\" href=\"{}{}/\"><strong>{}</strong><span>{}</span></a></li>".format(
        esc(root), esc(calculator["slug"]), esc(calculator["name"]), esc(calculator["blurb"]))


def render_home(data, root=""):
    names = {category["slug"]: category["name"] for category in data["categories"]}
    popular = [calculator for calculator in listed(data) if calculator.get("popular")]
    tiles = "".join(tile(calculator, root) for calculator in popular)
    categories = []
    for category in data["categories"]:
        count = len([calculator for calculator in listed(data) if calculator["category"] == category["slug"]])
        note = "<span class=\"count\">{} calculator{}</span>".format(count, "" if count == 1 else "s") if count else \
            "<span class=\"count soon\">Coming soon</span>"
        categories.append("<li><a class=\"tile\" href=\"{}category/{}/\"><strong>{}</strong><span>{}</span>{}</a></li>".format(
            esc(root), esc(category["slug"]), esc(names[category["slug"]]), esc(category["blurb"]), note))
    page = fill(read_template("index.html"), base_values(root))
    page = page.replace("<!-- omnicalc:popular -->", "<ul class=\"tiles\">{}</ul>".format(tiles))
    return page.replace("<!-- omnicalc:categories -->", "<ul class=\"tiles\">{}</ul>".format("".join(categories)))


def render_category(data, category):
    root = "../../"
    members = [calculator for calculator in listed(data) if calculator["category"] == category["slug"]]
    values = dict(base_values(root), category_name=category["name"], category_lower=category["name"].lower(),
                  category_blurb=category["blurb"], category_blurb_lower=category["blurb"].lower())
    page = fill(read_template("category.html"), values)
    if members:
        listing = "<ul class=\"tiles\">{}</ul>".format("".join(tile(calculator, root) for calculator in members))
    else:
        listing = "<p class=\"soon-note\">These calculators are on the way. Search finds everything that's ready now.</p>"
    return page.replace("<!-- omnicalc:list -->", listing)


def render_text_page(name):
    return fill(read_template(name), base_values("../"))


def render_forward(target, name):
    """A page at an old address that forwards to the new one."""
    return ("<!DOCTYPE html>\n<html lang=\"en\">\n<head>\n<meta charset=\"utf-8\">\n<title>{name}</title>\n"
            "<meta http-equiv=\"refresh\" content=\"0; url={target}\">\n<link rel=\"canonical\" href=\"{target}\">\n"
            "</head>\n<body>\n<p>The {name} has moved to <a href=\"{target}\">its new page</a>.</p>\n</body>\n</html>\n").format(
                name=esc(name.lower()), target=esc(target))


def near_spellings(word):
    """The word with one letter left out, so a search with a letter missing
    ("morgage") still finds it. Short words are left as they are."""
    if len(word) < 5:
        return []
    return [word[:i] + word[i + 1:] for i in range(len(word))]


def search_index(data):
    names = {category["slug"]: category["name"] for category in data["categories"]}
    items = []
    for calculator in listed(data):
        parts = [calculator["name"], names[calculator["category"]], calculator["blurb"]] + calculator["keywords"]
        text = " ".join(parts).lower()
        near = sorted({spelling for word in re.findall(r"[a-z0-9]+", text) for spelling in near_spellings(word)})
        items.append({"name": calculator["name"], "url": calculator["slug"] + "/", "category": names[calculator["category"]],
                      "blurb": calculator["blurb"], "text": text, "near": near})
    return {"items": items}


def sitemap(data, base_url):
    paths = [""] + ["category/{}/".format(category["slug"]) for category in data["categories"]]
    paths += ["{}/".format(calculator["slug"]) for calculator in listed(data)] + ["guarantees/"]
    rows = "".join("<url><loc>{}{}</loc></url>".format(esc(base_url), esc(path)) for path in paths)
    return "<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n<urlset xmlns=\"http://www.sitemaps.org/schemas/sitemap/0.9\">{}</urlset>\n".format(rows)


def pinned_pyodide_version():
    with open(os.path.join(WEB_DIR, "package.json"), encoding="utf-8") as handle:
        return json.load(handle)["devDependencies"]["pyodide"]


def render_page(screen_key):
    """A calculator's page with its form and its example answer filled in, by
    the same renderer the browser runs (src/host/web_render.py) on the same
    engine (app.calculate on the desktop's example inputs)."""
    data = catalog()
    calculator = next(entry for entry in data["calculators"] if entry["screen"] == screen_key)
    category = next(entry for entry in data["categories"] if entry["slug"] == calculator["category"])
    values = dict(base_values("../"), name=calculator["name"], title=calculator["title"], description=calculator["description"],
                  intro=calculator["intro"], screen=screen_key, category_slug=category["slug"], category_name=category["name"])
    template = fill(read_template("calculator.html"), values)
    template_path = "calculator.html ({})".format(calculator["slug"])
    for mark in (FORM_MARK, ANSWER_MARK, RESULT_MARK):
        if template.count(mark) != 1:
            raise SystemExit("{} needs exactly one {}".format(template_path, mark))
    inputs = app.default_inputs(screen_key)
    result = app.calculate(screen_key, *inputs)
    rendered = web_render.render_result(screen_key, result, app.self_check(screen_key, inputs, result), inputs)
    page = template.replace(FORM_MARK, web_render.render_form(screen_key))
    page = page.replace(ANSWER_MARK, rendered["answer"])
    return page.replace(RESULT_MARK, rendered["details"])


def render_project_page(project_key):
    """A project's page: its picture and every linked part's answer, checked,
    then its one form, filled in by the same renderer the browser runs."""
    data = catalog()
    entry = next(item for item in data["projects"] if item["project"] == project_key)
    category = next(item for item in data["categories"] if item["slug"] == entry["category"])
    robots = "noindex" if entry.get("preview") else "index, follow"
    values = dict(base_values("../"), name=entry["name"], title=entry["title"], description=entry["description"],
                  intro=entry["intro"], project=project_key, category_slug=category["slug"], category_name=category["name"],
                  robots=robots)
    template = fill(read_template("project.html"), values)
    for mark in (FORM_MARK, ANSWER_MARK, RESULT_MARK):
        if template.count(mark) != 1:
            raise SystemExit("project.html ({}) needs exactly one {}".format(entry["slug"], mark))
    project = app.calculate_project(project_key, *app.default_project_inputs(project_key))
    rendered = web_render.render_project(project_key, project, app.self_check_project(project))
    page = template.replace(FORM_MARK, web_render.render_form(project_key))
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
    data = catalog()
    if calculator_pages() != web_render.PAGES:
        raise SystemExit("web/calculators.json and web_render.PAGES list different calculator pages")
    if project_pages() != web_render.PROJECT_PAGES:
        raise SystemExit("web/calculators.json and web_render.PROJECT_PAGES list different project pages")

    def write(path, text):
        target = os.path.join(out_dir, path)
        os.makedirs(os.path.dirname(target), exist_ok=True)
        with open(target, "w", encoding="utf-8") as handle:
            handle.write(text)

    write("index.html", render_home(data))
    for category in data["categories"]:
        write("category/{}/index.html".format(category["slug"]), render_category(data, category))
    write("guarantees/index.html", render_text_page("guarantees.html"))
    for screen_key, page_name in sorted(web_render.PAGES.items()):
        write(page_name, render_page(screen_key))
    for project_key, page_name in sorted(web_render.PROJECT_PAGES.items()):
        write(page_name, render_project_page(project_key))
    for calculator in data["calculators"]:
        if calculator.get("old"):
            write(calculator["old"], render_forward(calculator["slug"] + "/", calculator["name"]))
    write("search-index.json", json.dumps(search_index(data), separators=(",", ":")) + "\n")
    write("sitemap.xml", sitemap(data, site_settings()["base_url"]))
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
