"""The browser host's Python side: runs inside Pyodide, in a Web Worker.

The website runs the desktop app's own calculation path in the browser:
the pinned interpreter (vendor/Nova_Lang/novalang.py), the same screen
facades (src/app/*_screen.nova) and the same src/host/app.calculate(). This
module is only the doorway between JavaScript and that path. It passes
strings and JSON through and does NO arithmetic, like app.py
(tests/host/bridge_test.py parses this file too, with no exceptions allowed).

JavaScript calls (web/engine/engine-core.js):
    boot()                          -> JSON: {novalang, screens}
    calculate_json(key, inputs)     -> JSON: {ok: true, result, html: {answer, details}, ms}
                                       or {ok: false, error, ms}

Results are exactly what app.calculate returns (ints, scales, strings). For a
screen that has a web page (web_render.PAGES) the answer also carries the
result's HTML from src/host/web_render.py, the same renderer the build uses.
"""

import json
import os
import sys
import time

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from src.host import app, nova_runtime, web_render  # noqa: E402


def describe_field(field):
    """One input field as JSON-safe data: (key, label, default[, options])."""
    described = {"key": field[0], "label": field[1], "default": field[2]}
    options = app.field_options(field)
    if "choices" in options:
        described["choices"] = [list(choice) for choice in options["choices"]]
    if "rows" in options:
        described["rows"] = list(options["rows"])
    if options.get("hidden"):
        described["hidden"] = True
    return described


def describe():
    """Every screen as the desktop defines it (app.SCREENS): fields, summary, facade."""
    screens = []
    for screen in app.SCREENS:
        screens.append({
            "key": screen["key"],
            "title": screen["title"],
            "facade": screen["facade"].replace(os.sep, "/"),
            "fields": [describe_field(field) for field in screen["fields"]],
            "summary": [list(item) for item in screen["summary"]],
        })
    return screens


def boot():
    """Check the pinned interpreter version, then describe the screens."""
    version = nova_runtime.assert_pinned()
    return json.dumps({"novalang": version, "screens": describe()})


def calculate_json(screen_key, inputs_json):
    """app.calculate(screen_key, *inputs) with JSON in and out. A rejected input
    comes back as {ok: false, error} with NovaLang's own message. ms is the
    time inside app.calculate, as text, timed by app.elapsed_ms."""
    inputs = json.loads(inputs_json)
    start = time.perf_counter()
    try:
        result = app.calculate(screen_key, *inputs)
    except app.CalculationError as error:
        return json.dumps({"ok": False, "error": str(error), "ms": "{:.1f}".format(app.elapsed_ms(start))})
    ms = "{:.1f}".format(app.elapsed_ms(start))
    answer = {"ok": True, "result": result, "ms": ms}
    if screen_key in web_render.PAGES:
        answer["html"] = web_render.render_result(screen_key, result)
    return json.dumps(answer)
