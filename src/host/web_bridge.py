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
    calculate_page_json(key, inputs) -> JSON: {ok: true, html: {answer, details}, ms[,
                                       check_pending]} or {ok: false, error, ms}
    check_page_json(key, inputs)    -> JSON: {ok: true, html, check_status, check_log, ms}
    (both page calls also take a project key: app.PROJECTS, see the end of this file)
A screen with a self-check (app.self_check) also carries `check` (the vote
and the three methods' results), check_status, and check_log: a JSON text the
page writes to the browser console when a check isn't verified. Nothing is
sent anywhere.
A page only shows the HTML, so calculate_page_json leaves the numbers out:
JavaScript can't hold an integer past 2^53 exactly, and engine-core refuses
one rather than round it, so a page answer with a big number (a 17-digit
amount, a large percentage) would otherwise fail. The HTML is formatted by
Python from the exact integers.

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
    check = app.self_check(screen_key, inputs, result)
    if check is not None:
        answer["check"] = check
        # For the page's console log (on the visitor's device only): text, so
        # no number passes through JavaScript.
        answer["check_status"] = check["status"]
        answer["check_log"] = json.dumps({"screen": screen_key, "inputs": inputs, "status": check["status"],
                                          "methods": check["methods"], "method_names": check["method_names"]}, sort_keys=True)
    if screen_key in web_render.PAGES:
        answer["html"] = web_render.render_result(screen_key, result, check, inputs)
    return json.dumps(answer)


# A page's last unchecked result, kept for check_page_json (one per screen).
_pending = {}


def calculate_page_json(screen_key, inputs_json):
    """A calculator page's first answer: its HTML only, no numbers (plus an
    error or the time). A screen with a self-check answers at once, before
    the check (Sean, 2027-01-01): check_pending is true, the page shows the
    answer dimmed as "checking", and check_page_json gives the checked HTML."""
    inputs = json.loads(inputs_json)
    start = time.perf_counter()
    if screen_key in app.PROJECTS_BY_KEY:
        return calculate_project_page(screen_key, inputs_json, inputs, start)
    try:
        result = app.calculate(screen_key, *inputs)
    except app.CalculationError as error:
        return json.dumps({"ok": False, "error": str(error), "ms": "{:.1f}".format(app.elapsed_ms(start))})
    ms = "{:.1f}".format(app.elapsed_ms(start))
    if screen_key not in app.SELF_CHECK_FIELDS:
        return json.dumps({"ok": True, "ms": ms, "html": web_render.render_result(screen_key, result)})
    _pending[screen_key] = (inputs_json, result)
    return json.dumps({"ok": True, "ms": ms, "check_pending": True, "html": web_render.render_checking(screen_key, result)})


def check_page_json(screen_key, inputs_json):
    """The self-check of a page's answer, as the checked HTML that replaces
    the dimmed one: {ok, html, check_status, check_log, ms} (ms: the check's
    time). Uses the result calculate_page_json just made for these inputs,
    or calculates it again."""
    inputs = json.loads(inputs_json)
    start = time.perf_counter()
    if screen_key in app.PROJECTS_BY_KEY:
        return check_project_page(screen_key, inputs_json, inputs, start)
    pending = _pending.pop(screen_key, None)
    if pending is not None and pending[0] == inputs_json:
        result = pending[1]
    else:
        try:
            result = app.calculate(screen_key, *inputs)
        except app.CalculationError as error:
            return json.dumps({"ok": False, "error": str(error), "ms": "{:.1f}".format(app.elapsed_ms(start))})
    check = app.self_check(screen_key, inputs, result)
    log = json.dumps({"screen": screen_key, "inputs": inputs, "status": check["status"],
                      "methods": check["methods"], "method_names": check["method_names"]}, sort_keys=True)
    return json.dumps({"ok": True, "ms": "{:.1f}".format(app.elapsed_ms(start)), "check_status": check["status"],
                       "check_log": log, "html": web_render.render_result(screen_key, result, check, inputs)})


# ---- project pages (app.PROJECTS): the same two steps for every part ----
# calculate_page_json and check_page_json take a project key as well as a
# screen key. The first answer is the picture and every part, marked
# "checking"; the check then checks each part with its own 2-of-3 vote and
# returns the checked HTML: each part with its own badge, and the picture
# only when no part was outvoted or failed (web_render.render_project).

def calculate_project_page(project_key, inputs_json, inputs, start):
    try:
        project = app.calculate_project(project_key, *inputs)
    except app.CalculationError as error:
        return json.dumps({"ok": False, "error": str(error), "ms": "{:.1f}".format(app.elapsed_ms(start))})
    ms = "{:.1f}".format(app.elapsed_ms(start))
    _pending[project_key] = (inputs_json, project)
    return json.dumps({"ok": True, "ms": ms, "check_pending": True,
                       "html": web_render.render_project(project_key, project, pending=True)})


def check_project_page(project_key, inputs_json, inputs, start):
    pending = _pending.pop(project_key, None)
    if pending is not None and pending[0] == inputs_json:
        project = pending[1]
    else:
        try:
            project = app.calculate_project(project_key, *inputs)
        except app.CalculationError as error:
            return json.dumps({"ok": False, "error": str(error), "ms": "{:.1f}".format(app.elapsed_ms(start))})
    checks = app.self_check_project(project)
    statuses = [check["status"] for check in checks if check is not None]
    status = "verified"
    if "majority" in statuses:
        status = "majority"
    if "failed" in statuses:
        status = "failed"
    log = json.dumps({"project": project_key, "inputs": inputs,
                      "parts": [{"screen": part["screen"], "status": check["status"], "methods": check["methods"],
                                 "method_names": check["method_names"]}
                                for part, check in zip(project["parts"], checks) if check is not None]}, sort_keys=True)
    return json.dumps({"ok": True, "ms": "{:.1f}".format(app.elapsed_ms(start)), "check_status": status,
                       "check_log": log, "html": web_render.render_project(project_key, project, checks)})
