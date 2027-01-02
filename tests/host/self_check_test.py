"""The self-check as the hosts use it (src/host/app.py, web_render, web_bridge).

- No false alarms: random everyday inputs on all five website calculators
  all come back "verified".
- What each outcome shows: a mark, a warning with the majority answer, or no
  number at all; a report link that only opens a prefilled GitHub issue; and
  a log that is written only on this computer.
"""
import json
import os
import random
import sys
import tempfile
import unittest
from urllib.parse import parse_qs, urlparse

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, REPO_ROOT)

from src.host import app, web_bridge, web_render  # noqa: E402


def money(rng, low, high):
    cents = rng.randint(low, high)
    return "{}.{:02d}".format(cents // 100, cents % 100)


def random_inputs(rng, screen):
    if screen == "mortgage":
        price = rng.randint(5000000, 200000000)
        return [money(rng, price, price), money(rng, 0, price // 2), str(rng.randint(0, 150000) / 10000),
                str(rng.randint(1, 40)), rng.choice(["", "0", money(rng, 1, 50000)]),
                rng.choice(["", "0", money(rng, 1, 2000000)]), rng.choice(["", money(rng, 1, 600000)])]
    if screen == "auto_loan":
        price = rng.randint(500000, 10000000)
        return [money(rng, price, price), rng.choice(["", money(rng, 0, price // 4)]), rng.choice(["", money(rng, 0, price // 4)]),
                str(rng.randint(0, 100000) / 10000), str(rng.randint(0, 250000) / 10000), str(rng.randint(1, 120))]
    if screen == "tip":
        return [money(rng, 1, 5000000), str(rng.randint(0, 300000) / 10000), str(rng.randint(1, 100))]
    if screen == "sales_tax":
        return [money(rng, 0, 100000000), str(rng.randint(0, 150000) / 10000)]
    if screen == "math":
        functions = ["sin", "cos", "ln", "exp", "sqrt", "atan"]
        expression = "{}({}) {} {}".format(rng.choice(functions), rng.randint(1, 50) / 7, rng.choice(["+", "*", "/"]), rng.randint(1, 9))
        return [expression, rng.choice(["rad", "deg"]), str(rng.randint(-400, 400)), "degF", rng.choice(["degC", "K"]), app.load_units_table()]
    if screen == "investments":
        rows = []
        prices = {}
        for _ in range(rng.randint(1, 4)):
            symbol = rng.choice(["VTI", "BND", "QQQ"])
            cost = rng.randint(100, 50000)
            prices.setdefault(symbol, money(rng, cost // 2, cost * 3))
            rows.append([symbol, str(rng.randint(1, 20000) / 100), money(rng, cost, cost), prices[symbol],
                         "20{:02d}-{:02d}-{:02d}".format(rng.randint(0, 26), rng.randint(1, 12), rng.randint(1, 28))])
        return [rows, "2027-01-01"]
    mode = rng.choice(["of", "is_what", "change"])
    return [mode, str(rng.randint(-10 ** 9, 10 ** 9) / 1000), str(rng.choice([1, -1]) * rng.randint(1, 10 ** 9) / 1000)]


class SelfCheckTest(unittest.TestCase):

    def test_agreeing_on_an_error_is_no_checkmark(self):
        typed = ["sqrt(-exp(-7000))", "rad", "", "m", "ft", app.load_units_table()]
        result = app.calculate("math", *typed)
        check = app.self_check("math", typed, result)
        self.assertEqual(check["status"], "verified")
        self.assertNotIn("all three agree", app.check_summary(check))
        self.assertIn("no number is shown", app.check_summary(check))
        self.assertNotIn("&#10003;", web_render.render_result("math", result, check, typed)["answer"])
    def test_random_everyday_inputs_all_verify(self):
        rng = random.Random(20270101)
        counts = {}
        for screen in app.SELF_CHECK_FIELDS:
            for _ in range(12):
                inputs = random_inputs(rng, screen)
                try:
                    result = app.calculate(screen, *inputs)
                except app.CalculationError:
                    continue
                check = app.self_check(screen, inputs, result)
                self.assertEqual(check["status"], "verified", "{} {}: {}".format(screen, inputs, check["methods"]))
                counts[screen] = counts.get(screen, 0) + 1
        self.assertEqual(set(counts), set(app.SELF_CHECK_FIELDS))

    def test_each_outcome_shows_the_right_thing(self):
        inputs = app.default_inputs("mortgage")
        result = app.calculate("mortgage", *inputs)
        verified = web_render.render_result("mortgage", result, app.self_check("mortgage", inputs, result), inputs)
        self.assertIn("Checked three independent ways", verified["answer"])
        self.assertIn("$2,022.62", verified["answer"])
        self.assertNotIn("Report this problem", verified["answer"])

        kept = web_render.render_result("mortgage", result, app.self_check("mortgage", inputs, result, [3]), inputs)
        self.assertIn("the third, a backward check, got a different result", kept["answer"])
        self.assertIn("$2,022.62", kept["answer"])
        self.assertIn("Report this problem", kept["answer"])
        self.assertTrue(kept["details"])

        outvoted = web_render.render_result("mortgage", result, app.self_check("mortgage", inputs, result, [1]), inputs)
        self.assertIn("the third, the calculator&#x27;s formula", outvoted["answer"])
        self.assertIn("<dd>$2,022.62</dd>", outvoted["answer"])
        self.assertEqual(outvoted["details"], "", "the outvoted result's tables and chart are not shown")

        failed = web_render.render_result("mortgage", result, app.self_check("mortgage", inputs, result, [1, 2]), inputs)
        self.assertIn("failed its self-check", failed["answer"])
        self.assertNotIn("$", failed["answer"].split("Report this problem")[0])
        self.assertEqual(failed["details"], "")

    def test_the_report_link_only_opens_a_prefilled_issue(self):
        inputs = app.default_inputs("tip")
        result = app.calculate("tip", *inputs)
        check = app.self_check("tip", inputs, result, [2])
        url = urlparse(app.report_url("tip", inputs, check))
        self.assertEqual((url.scheme, url.netloc, url.path), ("https", "github.com", "/ussdaedalus43821-cloud/OmniCalc/issues/new"))
        query = parse_qs(url.query)
        self.assertEqual(query["title"], ["Self-check majority: Tip"])
        body = query["body"][0]
        for text in ("Calculator: Tip", "- Bill: \"87.45\"", "- replay: ", "\"tip\": 1576", "Nothing was sent until you submitted"):
            self.assertIn(text, body)

    def test_the_log_stays_on_this_computer(self):
        inputs = app.default_inputs("sales_tax")
        result = app.calculate("sales_tax", *inputs)
        with tempfile.TemporaryDirectory() as scratch:
            path = os.path.join(scratch, "logs", "self-check.log")
            self.assertIsNone(app.log_self_check("sales_tax", inputs, app.self_check("sales_tax", inputs, result), path))
            self.assertFalse(os.path.exists(path))
            self.assertEqual(app.log_self_check("sales_tax", inputs, app.self_check("sales_tax", inputs, result, [1, 2]), path), path)
            with open(path, encoding="utf-8") as handle:
                record = json.loads(handle.readline())
        self.assertEqual((record["screen"], record["status"], record["inputs"]), ("sales_tax", "failed", inputs))
        self.assertEqual(len(record["methods"]), 3)

    def test_a_page_answers_at_once_then_the_check_replaces_it(self):
        # Sean, 2027-01-01: show the answer right away, marked "checking".
        inputs = json.dumps(["of", "15", "80"])
        first = json.loads(web_bridge.calculate_page_json("percentage", inputs))
        self.assertTrue(first["check_pending"])
        self.assertNotIn("check_status", first)
        self.assertIn("Checking this answer three independent ways", first["html"]["answer"])
        self.assertNotIn("Checked three independent ways", first["html"]["answer"])
        checked = json.loads(web_bridge.check_page_json("percentage", inputs))
        self.assertEqual(checked["check_status"], "verified")
        self.assertIsInstance(checked["check_log"], str)
        self.assertIn("Checked three independent ways", checked["html"]["answer"])
        self.assertNotIn("Checking this answer", checked["html"]["answer"])
        for answer in (first, checked):
            self.assertNotIn("check", answer)
            self.assertNotIn("result", answer)
        full = json.loads(web_bridge.calculate_json("percentage", inputs))
        self.assertEqual(full["check"]["status"], "verified")

    def test_a_check_without_a_fresh_answer_calculates_again(self):
        inputs = json.dumps(["49.99", "7.25"])
        checked = json.loads(web_bridge.check_page_json("sales_tax", inputs))
        self.assertEqual(checked["check_status"], "verified")
        refused = json.loads(web_bridge.check_page_json("sales_tax", json.dumps(["abc", "7"])))
        self.assertFalse(refused["ok"])

    def test_screens_without_a_self_check_answer_checked_at_once(self):
        page = json.loads(web_bridge.calculate_page_json("savings", json.dumps(app.default_inputs("savings"))))
        self.assertTrue(page["ok"])
        self.assertNotIn("check_pending", page)

    def test_screens_without_a_self_check_are_unchanged(self):
        inputs = app.default_inputs("savings")
        self.assertIsNone(app.self_check("savings", inputs, app.calculate("savings", *inputs)))


if __name__ == "__main__":
    unittest.main()
