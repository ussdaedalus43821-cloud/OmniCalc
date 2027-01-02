"""The website's HTML for a calculator: its form and its result, in two
parts: the answer in words (top of the page) and the details under it.

One renderer serves both places the site draws a result:
  - tools/build_web.py runs it on CPython at build time, so every page
    arrives with its example answer, chart and tables already filled in
    (instant on a slow phone, and readable by search engines);
  - the browser runs the same file in Pyodide after each Calculate
    (src/host/web_bridge.py returns its HTML with the result).
tests/web/parity_test.mjs checks that both give byte-identical HTML.

Bridge contract: NO arithmetic here. Every number comes from a NovaLang
facade; money is formatted by app.format_minor (the desktop's own
formatter), and chart shapes arrive already laid out in the SVG's
coordinates (see src/app/mortgage_screen.nova, chart()).
tests/host/web_host_test.py parses this file and fails on arithmetic.
Everything that comes from input or results is HTML-escaped.
"""

import html
import os
import sys

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from src.host import app  # noqa: E402

CURRENCY_SYMBOLS = {"USD": "$"}

# The screens that have a page on the website: screen key -> the page's path
# in the built site. web/calculators.json is the list the site is built from;
# tests/host/web_host_test.py checks that the two agree.
PAGES = {
    "mortgage": "mortgage/index.html",
    "auto_loan": "auto-loan/index.html",
    "tip": "tip/index.html",
    "percentage": "percentage/index.html",
    "sales_tax": "sales-tax/index.html",
}

# The project pages (app.PROJECTS): project key -> the page's path, as
# web/calculators.json "projects" lists them.
PROJECT_PAGES = {
    "buy_house": "buy-a-house/index.html",
}


def esc(text):
    return html.escape(str(text), quote=True)


def money_text(minor, result):
    symbol = CURRENCY_SYMBOLS.get(result["currency"], result["currency"] + " ")
    text = app.format_minor(minor, result["scale"])
    if text.startswith("-"):
        return "".join(["-", symbol, text[1:]])
    return "".join([symbol, text])


def value_text(value, kind, result):
    if kind == "money":
        return money_text(value, result)
    if kind == "phrase":
        if "number" in value:
            return app.format_value(value, kind, result["scale"])
        if "amount" not in value:
            return "".join([value["before"], value["after"]])
        return "".join([value["before"], money_text(value["amount"], result), value["after"]])
    return app.format_value(value, kind, result["scale"])


def phrase_html(value, result):
    """A phrase as HTML, with its amount (or number) in bold."""
    if "number" in value:
        number = app.format_minor(value["number"]["value"], value["number"]["scale"])
        return "".join([esc(value["before"]), "<strong>", esc(number), "</strong>", esc(value["after"])])
    if "amount" not in value:
        return esc("".join([value["before"], value["after"]]))
    return "".join([esc(value["before"]), "<strong>", esc(money_text(value["amount"], result)), "</strong>", esc(value["after"])])


def heading(name):
    return name.replace("_", " ").capitalize()


def table_html(columns, kinds, rows, result):
    head = "".join("<th scope=\"col\">{}</th>".format(esc(heading(name))) for name in columns)
    body = []
    for row in rows:
        cells = "".join("<td>{}</td>".format(esc(value_text(value, kind, result))) for value, kind in zip(row, kinds))
        body.append("<tr>{}</tr>".format(cells))
    return "<div class=\"table-wrap\"><table><thead><tr>{}</tr></thead><tbody>{}</tbody></table></div>".format(head, "".join(body))


def chart_html(chart, result):
    """A stacked-bar chart as inline SVG. Every coordinate is the facade's."""
    if chart["kind"] != "stacked_bars":
        raise ValueError("unknown chart kind " + chart["kind"])
    parts = ["<figure class=\"chart\"><svg viewBox=\"0 0 {} {}\" role=\"img\" aria-label=\"{}\">".format(
        chart["width"], chart["height"], esc(chart["title"]))]
    for bar in chart["bars"]:
        tip = "{}: {} {}, {} {}".format(bar["label"], chart["lower_name"].lower(), money_text(bar["lower"]["amount"], result),
                                        chart["upper_name"].lower(), money_text(bar["upper"]["amount"], result))
        parts.append("<g><title>{}</title>".format(esc(tip)))
        for part, css in (("lower", "series-lower"), ("upper", "series-upper")):
            shape = bar[part]
            parts.append("<rect class=\"{}\" x=\"{}\" y=\"{}\" width=\"{}\" height=\"{}\"></rect>".format(
                css, bar["x"], shape["y"], bar["width"], shape["height"]))
        parts.append("</g>")
    for label in chart["labels"]:
        parts.append("<text class=\"axis\" x=\"{}\" y=\"{}\" text-anchor=\"middle\">{}</text>".format(label["x"], chart["label_y"], esc(label["text"])))
    parts.append("</svg><figcaption><span class=\"key key-lower\"></span>{} <span class=\"key key-upper\"></span>{} "
                 "<span class=\"chart-note\">by {}. Tallest year: {}.</span></figcaption></figure>".format(
                     esc(chart["lower_name"]), esc(chart["upper_name"]), esc(chart["axis_label"].lower()),
                     esc(money_text(chart["peak"], result))))
    return "".join(parts)


def render_answer(screen_key, result):
    """The answer in words: the screen's answer_* phrases, one paragraph each.
    It goes at the top of the page, above the form on a phone."""
    lines = []
    for key, label, kind in app.SCREENS_BY_KEY[screen_key]["summary"]:
        value = result[key]
        if kind == "phrase" and key.startswith("answer_"):
            if "amount" in value or "number" in value or value["before"] or value["after"]:
                lines.append("<p>{}</p>".format(phrase_html(value, result)))
    return "".join(lines)


def render_details(screen_key, result):
    """Everything under the answer: the chart, key facts, tables and
    assumptions."""
    facts = []
    for key, label, kind in app.SCREENS_BY_KEY[screen_key]["summary"]:
        if kind == "phrase" and key.startswith("answer_"):
            continue
        facts.append("<div><dt>{}</dt><dd>{}</dd></div>".format(esc(label), esc(value_text(result[key], kind, result))))
    parts = []
    if "chart" in result:
        parts.append(chart_html(result["chart"], result))
    if facts:
        parts.append("<dl class=\"facts\">{}</dl>".format("".join(facts)))
    parts.append("<details><summary>{}</summary>{}</details>".format(
        esc(result.get("table_title", "Year-by-year table")),
        table_html(result["columns"], result["column_kinds"], result["rows"], result)))
    for extra in result.get("extra_tables", []):
        parts.append("<details><summary>{}</summary>{}</details>".format(
            esc(extra["title"]), table_html(extra["columns"], extra["column_kinds"], extra["rows"], result)))
    items = "".join("<li>{}</li>".format(esc(line)) for line in result["assumptions"])
    parts.append("<details><summary>How this was calculated</summary><ul>{}</ul></details>".format(items))
    return "".join(parts)


def report_html(screen_key, inputs, check):
    return ("<p class=\"report\"><a href=\"{}\" target=\"_blank\" rel=\"noopener\">Report this problem</a> "
            "<span>Opens a GitHub issue with the calculator, your inputs and the three results filled in, for you to "
            "review. Nothing is sent unless you submit it there.</span></p>").format(esc(app.report_url(screen_key, inputs, check)))


def render_checking(screen_key, result):
    """The answer before its self-check finishes: shown at once, with a
    "checking" line; the page dims it and blocks copying and printing until
    render_result's checked version replaces it."""
    pending = ("<p class=\"check check-pending\" role=\"status\"><span class=\"spinner\" aria-hidden=\"true\"></span>"
               "<span> Checking this answer three independent ways&hellip;</span></p>")
    return {"answer": "".join([render_answer(screen_key, result), pending]), "details": render_details(screen_key, result)}


def render_result(screen_key, result, check=None, inputs=None):
    """Both parts of a result, as the page fills them in: {answer, details}.

    With a self-check (app.self_check): "verified" adds a small mark under the
    answer; "majority" adds a warning and a report link, and when the
    calculator's own result was the one outvoted, shows only the answer the
    other two agree on (its tables and chart came from the outvoted result);
    "failed" shows no number at all, only the error and a report link."""
    if check is None:
        return {"answer": render_answer(screen_key, result), "details": render_details(screen_key, result)}
    summary = esc(app.check_summary(check))
    if check["status"] == "verified" and app.is_refusal(check.get("answer")):
        mark = "<p class=\"check check-none\">{}</p>".format(summary)
        return {"answer": "".join([render_answer(screen_key, result), mark]), "details": render_details(screen_key, result)}
    if check["status"] == "verified":
        mark = "<p class=\"check check-ok\"><span aria-hidden=\"true\">&#10003;</span> {}</p>".format(summary)
        return {"answer": "".join([render_answer(screen_key, result), mark]), "details": render_details(screen_key, result)}
    warning = "<div class=\"check check-{}\" role=\"alert\"><p>{}</p>{}</div>".format(
        esc(check["status"]), summary, report_html(screen_key, inputs, check))
    if check["status"] == "majority" and check["outvoted"] != 1:
        return {"answer": "".join([render_answer(screen_key, result), warning]), "details": render_details(screen_key, result)}
    if check["status"] == "majority":
        lines = app.check_lines(screen_key, check["answer"], result["scale"], lambda minor: money_text(minor, result))
        items = "".join("<div><dt>{}</dt><dd>{}</dd></div>".format(esc(label), esc(text)) for label, text in lines)
        return {"answer": "".join(["<dl class=\"facts\">", items, "</dl>", warning]), "details": ""}
    return {"answer": warning, "details": ""}


def render_form(screen_key):
    """The screen's input boxes, with the desktop's example values, in the
    order its facade takes them: a text box per field, or a drop-down for a
    field with choices. Rows fields aren't on the website yet. A project's
    form is its parts' fields, a shared field once (app.project_fields)."""
    fields = []
    if screen_key in app.PROJECTS_BY_KEY:
        form_fields = app.project_fields(screen_key)
    else:
        form_fields = app.SCREENS_BY_KEY[screen_key]["fields"]
    for index, field in enumerate(form_fields):
        options = app.field_options(field)
        label = "<label for=\"f-{key}\">{label}</label>".format(key=esc(field[0]), label=esc(field[1]))
        if "choices" in options:
            choices = "".join("<option value=\"{}\"{}>{}</option>".format(
                esc(value), " selected" if value == field[2] else "", esc(text)) for value, text in options["choices"])
            fields.append("{}<select id=\"f-{}\" name=\"{}\" data-order=\"{}\">{}</select>".format(
                label, esc(field[0]), esc(field[0]), index, choices))
        elif options and set(options) != {"signed"}:
            raise ValueError("render_form: {} field {} needs a widget the website doesn't have yet".format(screen_key, field[0]))
        else:
            box = "<input id=\"f-{}\" name=\"{}\" data-order=\"{}\" inputmode=\"decimal\" autocomplete=\"off\" value=\"{}\">".format(
                esc(field[0]), esc(field[0]), index, esc(field[2]))
            if options.get("signed"):
                # Some phone keypads for inputmode="decimal" have no minus key.
                box = "<span class=\"signed\">{}<button type=\"button\" class=\"sign\" data-sign-for=\"f-{}\" aria-label=\"Make {} negative or positive\">&plusmn;</button></span>".format(
                    box, esc(field[0]), esc(field[1]))
            fields.append("".join([label, box]))
    return "".join(fields)


# ---- project pages: the picture and the linked parts ----

def picture_phrase(value, result):
    """A shape's title or a legend value: plain text, or {before, amount, after}
    with the amount as money."""
    if isinstance(value, dict):
        return "".join([value["before"], money_text(value["amount"], result), value["after"]])
    return str(value)


def render_picture(picture, result):
    """The project's picture as inline SVG, then its legend: every number the
    picture shows, in words. Every coordinate is the picture facade's
    (src/app/pictures/*.nova, via src/app/picture.nova); this only writes it."""
    if picture["kind"] != "picture":
        raise ValueError("unknown picture kind " + picture["kind"])
    parts = ["<figure class=\"picture\"><svg viewBox=\"0 0 {} {}\" role=\"img\" aria-label=\"{}\">".format(
        picture["width"], picture["height"], esc(picture["title"]))]
    for shape in picture["shapes"]:
        kind = shape["kind"]
        if kind == "rect":
            parts.append("<rect class=\"{}\" x=\"{}\" y=\"{}\" width=\"{}\" height=\"{}\"><title>{}</title></rect>".format(
                esc(shape["class"]), shape["x"], shape["y"], shape["width"], shape["height"], esc(picture_phrase(shape["title"], result))))
        elif kind == "polygon":
            points = " ".join("{},{}".format(point[0], point[1]) for point in shape["points"])
            parts.append("<polygon class=\"{}\" points=\"{}\"><title>{}</title></polygon>".format(
                esc(shape["class"]), points, esc(picture_phrase(shape["title"], result))))
        elif kind == "line":
            parts.append("<line class=\"{}\" x1=\"{}\" y1=\"{}\" x2=\"{}\" y2=\"{}\"></line>".format(
                esc(shape["class"]), shape["x1"], shape["y1"], shape["x2"], shape["y2"]))
        elif kind == "label":
            if "text" in shape:
                words = shape["text"]
            else:
                words = picture_phrase(shape, result)
            parts.append("<text class=\"{}\" x=\"{}\" y=\"{}\" text-anchor=\"{}\">{}</text>".format(
                esc(shape["class"]), shape["x"], shape["y"], esc(shape["anchor"]), esc(words)))
        else:
            raise ValueError("unknown picture shape " + kind)
    items = []
    for item in picture["legend"]:
        if "amount" in item:
            value = money_text(item["amount"], result)
        else:
            value = item["text"]
        items.append("<li><span class=\"key {}\"></span>{}: <strong>{}</strong></li>".format(
            esc(item["class"]), esc(item["name"]), esc(value)))
    parts.append("</svg><figcaption><ul class=\"picture-legend\">{}</ul></figcaption></figure>".format("".join(items)))
    return "".join(parts)


def picture_trusted(checks):
    """The picture is drawn from the parts' own results, so it shows only when
    none of them was outvoted or failed its check."""
    for check in checks:
        if check is None:
            continue
        if check["status"] == "failed" or (check["status"] == "majority" and check["outvoted"] == 1):
            return False
    return True


def render_project(project_key, project, checks=None, pending=False):
    """A project page's result, as the page fills it in: {answer, details}.
    The answer is the picture, then each part's answer under its name with its
    own check badge; the details are each part's details. pending: the parts
    are shown before their checks finish (render_checking), as on a
    calculator page. A picture drawn from an outvoted or failed part is left
    out, with a line saying so."""
    first = project["parts"][0]["result"]
    answers = []
    details = []
    if checks is not None and not picture_trusted(checks):
        answers.append("<p class=\"picture-hidden\">The picture is hidden because one of the answers below didn&#x27;t pass its check.</p>")
    else:
        answers.append(render_picture(project["picture"], first))
    for index, part in enumerate(project["parts"]):
        if pending:
            rendered = render_checking(part["screen"], part["result"])
        elif checks is None:
            rendered = render_result(part["screen"], part["result"])
        else:
            rendered = render_result(part["screen"], part["result"], checks[index], part["inputs"])
        answers.append("<section class=\"part\" data-part=\"{}\"><h2>{}</h2>{}</section>".format(
            esc(part["screen"]), esc(part["name"]), rendered["answer"]))
        if rendered["details"]:
            details.append("<section class=\"part\" data-part=\"{}\"><h2>{} details</h2>{}</section>".format(
                esc(part["screen"]), esc(part["name"]), rendered["details"]))
    return {"answer": "".join(answers), "details": "".join(details)}
