"""Long runs past NovaLang's 4,000-digit cap are exact (src/core/bounds.nova).

Genesis found (2027-01-01) that a 100-year savings plan at 3.3333% showed
$76,263,158.43 in year 81 instead of $76,263,158.44: past the cap, tvm fell
back to the float closed form. Past the cap tvm and cashflow now use
certified bounds, and these tests hold them to an independent reference:
Python's fractions.Fraction, exact at any size, with the same half-up rule.

Every case here is chosen to be PAST the cap (checked), so it exercises the
bounds path, not the exact-integer path the .nova tests already cover.
"""
import os
import random
import sys
import unittest
from fractions import Fraction

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, REPO_ROOT)

from src.host import app, nova_runtime  # noqa: E402

MICRO = 1000000

PROBE = """
import "{root}/src/finance/tvm.nova" as tvm
import "{root}/src/finance/cashflow.nova" as cf
import "{root}/src/core/money.nova" as money
import "{root}/src/core/numbers.nova" as numbers

def usd(minor) {{
    return money.make(minor, 2, "USD")
}}
def ceiling_of(numerator, denominator) {{
    return money.round_ceiling(numerator, denominator)
}}
export def past_cap(k, den, n) {{
    let d = den * 1000000
    return not (numbers.pow_fits(d, n) and numbers.pow_fits(d + k, n))
}}
export def fv(pv, pmt, n, k, den) {{
    return tvm.fv(usd(pv), usd(pmt), n, {{num: k, den: den}}).minor
}}
export def pv(fv, pmt, n, k, den) {{
    return tvm.pv(usd(fv), usd(pmt), n, {{num: k, den: den}}).minor
}}
export def pmt(pv, fv, n, k, den) {{
    return tvm.pmt(usd(pv), usd(fv), n, {{num: k, den: den}}).minor
}}
export def pmt_up(pv, fv, n, k, den) {{
    return tvm.pmt_rounded(usd(pv), usd(fv), n, {{num: k, den: den}}, ceiling_of).minor
}}
export def npv(k, den, periods, amounts) {{
    let flows = []
    for i = 0 to len(periods) - 1 {{
        append(flows, {{period: periods[i], amount: usd(amounts[i])}})
    }}
    return cf.npv({{num: k, den: den}}, flows).minor
}}
"""


def half_up(value):
    """Fraction -> int, halves away from zero (money.round_half_up_whole)."""
    n, d = value.numerator, value.denominator
    if n >= 0:
        return (2 * n + d) // (2 * d)
    return -((2 * -n + d) // (2 * d))


def ceiling(value):
    return -((-value.numerator) // value.denominator)


def reference_fv(pv, pmt, n, r):
    g = (1 + r) ** n
    return -(pv * g + pmt * (g - 1) / r)


def reference_pv(fv, pmt, n, r):
    g = (1 + r) ** n
    return -(fv + pmt * (g - 1) / r) / g


def reference_pmt(pv, fv, n, r):
    g = (1 + r) ** n
    return -(pv * g + fv) * r / (g - 1)


class LongRunsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        nova_runtime.assert_pinned()
        cls.nova = nova_runtime.load_novalang().Nova()
        cls.nova.exec(PROBE.format(root=REPO_ROOT.replace(os.sep, "/")))

    def call(self, name, *args):
        return self.nova.call(name, *args)

    def test_genesis_case_year_81_is_exact(self):
        # $1,000,000 initial, $12,345.67 a month, 3.3333% a year, year 81.
        self.assertTrue(self.call("past_cap", 33333, 12, 972))
        self.assertEqual(self.call("fv", -100000000, -1234567, 972, 33333, 12), 7626315844)

    def test_the_savings_screen_matches_fractions_every_year_for_100_years(self):
        result = app.calculate("savings", "fv", "1,000,000", "12,345.67", "3.3333", "100", "")
        r = Fraction(33333, 12 * MICRO)
        for year, _contributed, _interest, balance in result["rows"]:
            self.assertEqual(balance, half_up(reference_fv(-100000000, -1234567, year * 12, r)), "year {}".format(year))

    def test_time_to_goal_is_the_first_month_that_reaches_it(self):
        for initial, monthly, target in [(100000, 50000, 250000000), (100000000, 1234567, 7626315844), (0, 100000, 100000000)]:
            result = app.calculate("savings", "n", str(initial / 100), str(monthly / 100), "3.3333", "", str(target / 100))
            r = Fraction(33333, 12 * MICRO)
            months = result["months"]
            self.assertGreaterEqual(half_up(reference_fv(-initial, -monthly, months, r)), target)
            self.assertLess(half_up(reference_fv(-initial, -monthly, months - 1, r)), target)

    def test_random_long_runs_match_fractions(self):
        rng = random.Random(20270101)
        checked = 0
        while checked < 24:
            den = rng.choice([12, 26, 52, 7])
            k = rng.choice([1, -1]) * rng.randint(1, 120000) if checked % 3 == 0 else rng.randint(1, 120000)
            n = rng.randint(500, 1500)
            if not self.call("past_cap", k, den, n):
                continue
            r = Fraction(k, den * MICRO)
            a = rng.randint(-10 ** 9, 10 ** 9)
            b = rng.randint(-10 ** 7, 10 ** 7)
            label = "k={} den={} n={} a={} b={}".format(k, den, n, a, b)
            self.assertEqual(self.call("fv", a, b, n, k, den), half_up(reference_fv(a, b, n, r)), "fv " + label)
            self.assertEqual(self.call("pv", a, b, n, k, den), half_up(reference_pv(a, b, n, r)), "pv " + label)
            self.assertEqual(self.call("pmt", a, b, n, k, den), half_up(reference_pmt(a, b, n, r)), "pmt " + label)
            self.assertEqual(self.call("pmt_up", a, b, n, k, den), ceiling(reference_pmt(a, b, n, r)), "pmt_up " + label)
            checked += 1

    def test_half_cent_neighbours_round_the_right_way(self):
        # Balances whose exact value sits just above and just below a half
        # cent, past the cap: found by search, then held to the reference.
        rng = random.Random(7)
        r = Fraction(33333, 12 * MICRO)
        g = (1 + r) ** 1200
        found = 0
        for _ in range(4000):
            pv = -rng.randint(1, 10 ** 8)
            exact = -(pv * g)
            frac = exact - (exact.numerator // exact.denominator)
            if abs(frac - Fraction(1, 2)) < Fraction(1, 1000):
                self.assertEqual(self.call("fv", pv, 0, 1200, 33333, 12), half_up(exact), "pv={}".format(pv))
                found += 1
                if found == 3:
                    break
        self.assertEqual(found, 3)

    def test_npv_past_the_cap_matches_fractions(self):
        rng = random.Random(42)
        for k, den in [(65000, 12), (-40000, 12), (33333, 26), (1, 1024)]:
            periods = list(range(0, 800))
            amounts = [-10 ** 8] + [rng.choice([150000, 150000, 150000, 90001]) for _ in periods[1:]]
            self.assertTrue(self.call("past_cap", k, den, periods[-1]))
            r = Fraction(k, den * MICRO)
            exact = sum(Fraction(amount) / (1 + r) ** period for period, amount in zip(periods, amounts))
            self.assertEqual(self.call("npv", k, den, periods, amounts), half_up(exact), "k={} den={}".format(k, den))


if __name__ == "__main__":
    unittest.main()
