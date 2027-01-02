"""The website's host side keeps the bridge contract: no math outside NovaLang.

Run: python3 -m unittest discover -s tests/host -p "*_test.py" -t .

- src/host/web_bridge.py and src/host/web_render.py (the Python the browser
  runs) do no arithmetic at all, checked the same way as app.py, and the
  renderer escapes what it shows.
- web/engine/*.js and the test page's script do no arithmetic: after
  comments and strings are removed, none of - * / % (or ++ -- += -= *= /= %=),
  Math., Number(, parseInt, parseFloat, BigInt(, toFixed, template strings or
  regex literals may appear. `+` is allowed because it joins strings; a
  reviewer checks that no `+` adds numbers.
- tools/build_web.py bundles exactly the desktop's calculation files, byte for
  byte, with the pinned NovaLang, and pins Pyodide from web/package.json. The
  bundle folder holds the manifest's files and nothing else. (That the engine
  refuses a bundle with a file added, missing or changed is checked under
  Pyodide by tests/web/parity_test.mjs.)
"""

import ast
import hashlib
import json
import os
import re
import sys
import tempfile
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, REPO_ROOT)

from src.host import app, nova_runtime, web_bridge, web_render  # noqa: E402
from tests.host.bridge_test import is_string_concatenation  # noqa: E402
from tools import build_web  # noqa: E402

WEB_DIR = os.path.join(REPO_ROOT, "web")
JS_FILES = ["site.js", "engine/engine-core.js", "engine/worker.js", "engine/client.js", "engine/page.js"]
FORBIDDEN_JS = ["++", "--", "+=", "-=", "*=", "/=", "%=", "-", "*", "/", "%", "`",
                "Math.", "Number(", "parseInt", "parseFloat", "BigInt(", "toFixed"]


def strip_js(source):
    """JavaScript with comments removed and every '...' / "..." string emptied."""
    out = []
    i = 0
    while i < len(source):
        pair = source[i:i + 2]
        if pair == "//":
            end = source.find("\n", i)
            i = len(source) if end < 0 else end
        elif pair == "/*":
            end = source.find("*/", i + 2)
            i = len(source) if end < 0 else end + 2
        elif source[i] in "'\"":
            quote = source[i]
            i += 1
            while i < len(source) and source[i] != quote:
                i += 2 if source[i] == "\\" else 1
            i += 1
            out.append(quote + quote)
        else:
            out.append(source[i])
            i += 1
    return "".join(out)


def inline_scripts(html):
    return [body for attributes, body in re.findall(r"<script([^>]*)>(.*?)</script>", html, re.S) if "src=" not in attributes]


class WebHostTest(unittest.TestCase):
    def test_web_bridge_and_renderer_do_no_arithmetic(self):
        arithmetic = (ast.Add, ast.Sub, ast.Mult, ast.Div, ast.FloorDiv, ast.Mod, ast.Pow)
        offenders = []
        for module in (web_bridge, web_render):
            with open(module.__file__, encoding="utf-8") as handle:
                tree = ast.parse(handle.read())
            for node in ast.walk(tree):
                if isinstance(node, (ast.BinOp, ast.AugAssign)) and isinstance(node.op, arithmetic):
                    if isinstance(node.op, ast.Add) and is_string_concatenation(node):
                        continue
                    offenders.append("{} line {}".format(os.path.basename(module.__file__), node.lineno))
        self.assertEqual(offenders, [], "arithmetic in the web host breaks the bridge contract")

    def test_rendered_html_escapes_what_it_shows(self):
        result = app.calculate("mortgage", *app.default_inputs("mortgage"))
        result["answer_payment"] = {"before": "<script>", "amount": 1, "after": "&"}
        rendered = web_render.render_result("mortgage", result)
        self.assertNotIn("<script>", rendered["answer"] + rendered["details"])
        self.assertIn("&lt;script&gt;<strong>$0.01</strong>&amp;", rendered["answer"])

    def test_the_mortgage_page_arrives_with_its_answer(self):
        page = build_web.render_page("mortgage")
        self.assertNotIn("omnicalc:", page)
        self.assertIn("Your monthly payment is <strong>$2,547.62</strong> with property tax and insurance.", page)
        self.assertIn("Principal and interest are <strong>$2,022.62</strong> of it.", page)
        self.assertIn('value="400,000.00"', page)
        self.assertEqual(page.count("class=\"ad-slot"), 2)
        # On a phone the answer comes before the form, so it's on the first screen.
        self.assertLess(page.index("Your monthly payment is"), page.index("<form class=\"inputs\""))
        self.assertLess(page.index("<form class=\"inputs\""), page.index("<svg"))

    def test_the_js_checker_catches_arithmetic(self):
        self.assertIn("*", strip_js("const x = a * b;"))
        self.assertNotIn("*", strip_js("const x = '*'; /* a * b */ // c * d"))
        self.assertIn("-", strip_js('const x = "a\\"" - 1;'))

    def test_web_javascript_does_no_arithmetic(self):
        sources = {}
        for name in JS_FILES:
            with open(os.path.join(WEB_DIR, name), encoding="utf-8") as handle:
                sources[name] = handle.read()
        with open(os.path.join(WEB_DIR, "test.html"), encoding="utf-8") as handle:
            for number, script in enumerate(inline_scripts(handle.read())):
                sources["test.html script {}".format(number)] = script
        self.assertIn("test.html script 0", sources)
        offenders = []
        for name, source in sources.items():
            code = strip_js(source)
            for token in FORBIDDEN_JS:
                if token in code:
                    offenders.append("{}: {!r}".format(name, token))
        self.assertEqual(offenders, [], "arithmetic in the web host breaks the bridge contract")

    def test_build_bundles_the_desktop_files_byte_for_byte(self):
        with tempfile.TemporaryDirectory() as scratch:
            out = os.path.join(scratch, "dist")
            manifest, config = build_web.build(out, "cdn")
            paths = [entry["path"] for entry in manifest["files"]]
            self.assertEqual(paths, build_web.bundle_paths())
            built = sorted(os.path.relpath(os.path.join(directory, name), os.path.join(out, "bundle")).replace(os.sep, "/")
                           for directory, _, names in os.walk(os.path.join(out, "bundle")) for name in names)
            self.assertEqual(built, paths, "the bundle folder must hold exactly the manifest's files")
            for directory, _, names in os.walk(os.path.join(REPO_ROOT, "src")):
                for name in names:
                    if name.endswith(".nova"):
                        relative = os.path.relpath(os.path.join(directory, name), REPO_ROOT).replace(os.sep, "/")
                        self.assertIn(relative, paths)
            for entry in manifest["files"]:
                with open(os.path.join(REPO_ROOT, entry["path"]), "rb") as handle:
                    original = handle.read()
                with open(os.path.join(out, "bundle", entry["path"]), "rb") as handle:
                    self.assertEqual(handle.read(), original, entry["path"])
                self.assertEqual(entry["sha256"], hashlib.sha256(original).hexdigest())
            self.assertIn("vendor/Nova_Lang/novalang.py", paths)
            self.assertIn("vendor/Nova_Lang/tools/nova-typecheck.py", paths)
            self.assertEqual(manifest["novalang_version"], nova_runtime.PINNED_VERSION)
            self.assertEqual(manifest["novalang_commit"], nova_runtime.PINNED_COMMIT)
            with open(os.path.join(WEB_DIR, "package.json"), encoding="utf-8") as handle:
                pinned = json.load(handle)["devDependencies"]["pyodide"]
            self.assertRegex(pinned, r"^\d+\.\d+\.\d+$", "pin an exact Pyodide release")
            self.assertEqual(config["pyodide_version"], pinned)
            self.assertEqual(config["pyodide_index_url"], "https://cdn.jsdelivr.net/pyodide/v{}/full/".format(pinned))
            for name in build_web.PAGE_FILES + ["index.html", "search-index.json", "sitemap.xml", "guarantees/index.html"] + list(web_render.PAGES.values()) + list(web_render.PROJECT_PAGES.values()):
                self.assertTrue(os.path.isfile(os.path.join(out, name)), name)
            self.assertEqual(config["pages"], web_render.PAGES)
            for category in build_web.catalog()["categories"]:
                self.assertTrue(os.path.isfile(os.path.join(out, "category", category["slug"], "index.html")), category["slug"])
            # The old addresses still work: each forwards to the new page.
            for calculator in build_web.catalog()["calculators"]:
                with open(os.path.join(out, calculator["old"]), encoding="utf-8") as handle:
                    self.assertIn('url={}/"'.format(calculator["slug"]), handle.read())
            self.assertTrue(os.path.isfile(os.path.join(out, ".nojekyll")), "GitHub Pages would drop __init__.py without it")

    def test_every_page_arrives_with_its_answer_first(self):
        home = build_web.render_home(build_web.catalog())
        for screen_key, page_name in web_render.PAGES.items():
            with self.subTest(page=page_name):
                page = build_web.render_page(screen_key)
                self.assertNotIn("omnicalc:", page)
                self.assertNotIn("{{", page)
                self.assertIn('data-screen="{}"'.format(screen_key), page)
                self.assertLess(page.index('<section id="answer"'), page.index("<form class=\"inputs\""))
                self.assertIn("<strong>", page[page.index('<section id="answer"'):page.index("<form class=\"inputs\"")])
                self.assertIn('href="{}"'.format(page_name.replace("index.html", "")), home)

    def test_the_site_list_and_the_renderer_agree(self):
        self.assertEqual(build_web.calculator_pages(), web_render.PAGES)
        self.assertEqual(build_web.project_pages(), web_render.PROJECT_PAGES)

    def test_a_project_page_has_a_picture_and_every_part_checked(self):
        page = build_web.render_project_page("buy_house")
        self.assertNotIn("omnicalc:", page)
        self.assertNotIn("{{", page)
        self.assertIn('data-screen="buy_house" data-live="true"', page)
        answer = page[page.index('<section id="answer"'):page.index("<form class=\"inputs\"")]
        # the picture, drawn from the checked mortgage result: the front wall
        # split 20/80 and the month's column, each shape titled with its amount
        self.assertIn('<rect class="pic-down" x="48" y="235" width="256" height="27"><title>Down payment: $80,000.00</title></rect>', answer)
        self.assertIn('<rect class="pic-pi" x="424" y="103" width="88" height="159"><title>Principal and interest: $2,022.62 a month</title></rect>', answer)
        # every number it draws is also in words
        for words in ("Down payment: <strong>$80,000.00</strong>", "Loan: <strong>$320,000.00</strong>",
                      "Property tax a month: <strong>$400.00</strong>", "Insurance a month: <strong>$125.00</strong>"):
            self.assertIn(words, answer)
        self.assertIn('<section class="part" data-part="mortgage"><h2>Mortgage</h2>', answer)
        self.assertIn("Checked three independent ways: all three agree.", answer)
        # one form: the mortgage's seven boxes, in its facade's order
        self.assertEqual(web_render.render_form("buy_house"), web_render.render_form("mortgage"))
        # a preview: built, but not linked, searched or indexed
        self.assertIn('<meta name="robots" content="noindex">', page)
        data = build_web.catalog()
        self.assertNotIn("buy-a-house", json.dumps(build_web.search_index(data)))
        self.assertNotIn("buy-a-house", build_web.sitemap(data, "https://example.org/"))
        self.assertNotIn("buy-a-house", build_web.render_home(data))

    def test_a_project_picture_is_hidden_when_a_part_fails_its_check(self):
        project = app.calculate_project("buy_house", *app.default_project_inputs("buy_house"))
        checks = app.self_check_project(project)
        self.assertEqual([check["status"] for check in checks], ["verified"])
        failed = [{"status": "failed", "answer": {}, "agreeing": [], "outvoted": 0, "methods": [{"error": "test"}], "method_names": ["self-check"]}]
        html = web_render.render_project("buy_house", project, failed)
        self.assertNotIn("<svg", html["answer"])
        self.assertIn("The picture is hidden", html["answer"])
        outvoted = [dict(checks[0], status="majority", outvoted=1)]
        self.assertNotIn("<svg", web_render.render_project("buy_house", project, outvoted)["answer"])

    def test_a_project_page_answer_and_its_check(self):
        inputs = json.dumps(["500,000", "100,000", "7", "30", "", "6,000", ""])
        first = json.loads(web_bridge.calculate_page_json("buy_house", inputs))
        self.assertTrue(first["check_pending"])
        self.assertIn("check-pending", first["html"]["answer"])
        checked = json.loads(web_bridge.check_page_json("buy_house", inputs))
        self.assertEqual(checked["check_status"], "verified")
        self.assertIn("Property tax a month: <strong>$500.00</strong>", checked["html"]["answer"])
        self.assertNotIn("Insurance a month", checked["html"]["answer"])
        refused = json.loads(web_bridge.calculate_page_json("buy_house", json.dumps(["500,000", "600,000", "7", "30", "", "", ""])))
        self.assertFalse(refused["ok"])
        self.assertIn("down payment must be less than the home price", refused["error"])

    def test_the_name_is_in_one_place(self):
        # Every page takes the site's name from web/site.json.
        name = build_web.site_settings()["name"]
        for page in [build_web.render_home(build_web.catalog()), build_web.render_page("tip"), build_web.render_text_page("guarantees.html")]:
            self.assertIn(name, page)
        for template in os.listdir(os.path.join(WEB_DIR, "pages")):
            if template.endswith(".html"):
                with open(os.path.join(WEB_DIR, "pages", template), encoding="utf-8") as handle:
                    self.assertNotIn(name, handle.read(), template)

    def test_search_finds_everyday_words_and_near_spellings(self):
        items = build_web.search_index(build_web.catalog())["items"]
        by_name = {item["name"]: item for item in items}
        self.assertIn("house payment", by_name["Mortgage calculator"]["text"])
        self.assertIn("morgage", by_name["Mortgage calculator"]["near"])

    def test_a_choice_field_is_a_drop_down(self):
        form = web_render.render_form("percentage")
        self.assertIn('<select id="f-mode" name="mode" data-order="0">', form)
        self.assertIn('<option value="of" selected>What is X% of Y?</option>', form)
        self.assertIn('data-order="2"', form)

    def test_a_signed_field_gets_a_plus_minus_button(self):
        form = web_render.render_form("percentage")
        self.assertEqual(form.count('class="sign"'), 2)
        self.assertIn('data-sign-for="f-x"', form)
        self.assertNotIn('class="sign"', web_render.render_form("tip"))

    def test_a_page_answer_carries_html_and_no_numbers(self):
        big = json.loads(web_bridge.calculate_page_json("percentage", json.dumps(["of", "999999999999999", "999999999999999"])))
        self.assertTrue(big["ok"])
        self.assertNotIn("result", big)
        self.assertIn("9,999,999,999,999,980,000,000,000,000.01", big["html"]["answer"])
        refused = json.loads(web_bridge.calculate_page_json("tip", json.dumps(["50", "20", "0"])))
        self.assertFalse(refused["ok"])
        self.assertIn("error", refused)

    def test_pages_workflow_publishes_only_after_the_parity_gate(self):
        with open(os.path.join(REPO_ROOT, ".github", "workflows", "pages.yml"), encoding="utf-8") as handle:
            workflow = handle.read()
        gate = workflow.index("node tests/web/parity_test.mjs")
        self.assertLess(workflow.index("python3 tools/build_web.py"), gate)
        self.assertLess(gate, workflow.index("tools/publish_pages.sh"))
        self.assertIn("branches: [main]", workflow)

    def test_build_refuses_to_replace_a_folder_that_is_not_a_build(self):
        with tempfile.TemporaryDirectory() as scratch:
            with open(os.path.join(scratch, "keep.txt"), "w", encoding="utf-8") as handle:
                handle.write("not a build")
            with self.assertRaises(SystemExit):
                build_web.build(scratch, "cdn")
            self.assertTrue(os.path.isfile(os.path.join(scratch, "keep.txt")))

    def test_describe_matches_the_desktop_screens(self):
        booted = json.loads(web_bridge.boot())
        self.assertEqual(booted["novalang"], nova_runtime.PINNED_VERSION)
        self.assertEqual([screen["key"] for screen in booted["screens"]], web_bridge.app.SCREEN_KEYS)
        for screen in booted["screens"]:
            defaults = [field["default"] for field in screen["fields"]]
            self.assertEqual(defaults, web_bridge.app.default_inputs(screen["key"]))

    def test_calculate_json_matches_app_calculate(self):
        inputs = web_bridge.app.default_inputs("amortization")
        answer = json.loads(web_bridge.calculate_json("amortization", json.dumps(inputs)))
        self.assertTrue(answer["ok"])
        self.assertEqual(answer["result"], web_bridge.app.calculate("amortization", *inputs))
        rejected = json.loads(web_bridge.calculate_json("amortization", json.dumps(["abc", "6.5", "360", "0"])))
        self.assertEqual(rejected["ok"], False)
        self.assertEqual(rejected["error"], 'parse: principal "abc" is not a number')


if __name__ == "__main__":
    unittest.main()
