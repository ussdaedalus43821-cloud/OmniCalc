#!/usr/bin/env python3
"""Write the desktop engine's answers for tests/web/parity_test.mjs to match.

    python3 tests/web/make_reference.py reference.json

Runs every case below on CPython through src/host/web_bridge.calculate_json,
the same call the browser makes, and records each answer as canonical JSON
(sorted keys, the timing left out). The cases are:
  - every screen's example inputs (app.default_inputs);
  - every canonical input set in tests/host/bridge_test.py (SCREEN_INPUTS),
    including the 20-position portfolio;
  - INVALID_CASES: inputs NovaLang rejects, so error messages must match too.
"""

import json
import os
import sys

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, REPO_ROOT)

from src.host import app, nova_runtime, web_bridge  # noqa: E402
from tests.host.bridge_test import SCREEN_INPUTS  # noqa: E402

INVALID_CASES = [
    ("amortization", ["abc", "6.5", "360", "0"]),
    ("amortization", ["-5", "6.5", "360", "0"]),
    ("amortization", ["200,000", "6.5", "0", "0"]),
    ("savings", ["fv", "10,000", "500", "-100", "30", ""]),
    ("refinance", ["200,000", "5", "360", "1,073.64", "6.5", "360", "6,000"]),
    ("debt_payoff", [[["Card", "6,000", "24.99", "150"]], "10", "avalanche"]),
    ("investments", [[["VTI", "10", "150", "195.17", "2025-13-01"]], "2025-10-31"]),
    ("math", ["2 +", "rad", "1", "psi", "Pa", app.load_units_table()]),
    ("auto_loan", ["10,000", "10,000", "", "0", "5", "60"]),
    ("tip", ["50", "20", "0"]),
    ("percentage", ["is_what", "5", "0"]),
    ("sales_tax", ["10", "7.06255"]),
    ("auto_loan", ["0.01", "", "", "0", "0", "12"]),
    ("percentage", ["of", "1000000000000000", "1"]),
]

# Edge cases Genesis found in PR 19 (percent change below zero and tiny changes).
EDGE_CASES = [
    ("percentage", ["change", "-10", "-20"]),
    ("percentage", ["change", "-10", "-5"]),
    ("percentage", ["change", "1000000000", "999999999"]),
    ("percentage", ["of", "0.000001", "0.000001"]),
]

# Page answers (web_bridge.calculate_page_json), which carry only HTML: these
# have numbers past 2^53 that a JavaScript number can't hold, so the browser
# must show them from the page path.
PAGE_CASES = [
    ("percentage", ["change", "0.000001", "999999999999999.999999"]),
    ("percentage", ["of", "999999999999999", "999999999999999"]),
    ("sales_tax", ["1,000,000,000,000", "99.9999"]),
]


# Long runs past NovaLang's 4,000-digit cap (certified bounds, src/core/bounds.nova).
LONG_CASES = [
    ("savings", ["fv", "1,000,000", "12,345.67", "3.3333", "100", ""]),
    ("savings", ["pmt", "1,000", "", "3.3333", "100", "50,000,000"]),
]

# A dated investment worth $0: a $100 loss at -100% (Genesis, 2027-01-01).
ZERO_VALUE_CASES = [
    ("investments", [[["VTI", "1", "100", "0", "2025-01-02"]], "2025-10-31"]),
]


def canonical(raw):
    """A calculate_json answer without its timing, as sorted-key JSON."""
    answer = json.loads(raw)
    answer.pop("ms")
    return json.dumps(answer, sort_keys=True)


def cases():
    found = [(key, app.default_inputs(key), "example") for key in app.SCREEN_KEYS]
    for key, input_sets in SCREEN_INPUTS.items():
        found.extend((key, list(inputs), "bridge_test") for inputs in input_sets)
    found.extend((key, inputs, "invalid") for key, inputs in INVALID_CASES)
    found.extend((key, inputs, "edge") for key, inputs in EDGE_CASES)
    found.extend((key, inputs, "long") for key, inputs in LONG_CASES)
    found.extend((key, inputs, "zero value") for key, inputs in ZERO_VALUE_CASES)
    return found


def main(argv):
    if len(argv) != 1:
        print(__doc__)
        return 2
    version = nova_runtime.assert_pinned()
    records = []
    for key, inputs, kind in cases():
        raw = web_bridge.calculate_json(key, json.dumps(inputs))
        records.append({"screen": key, "kind": kind, "inputs": inputs, "canonical": canonical(raw)})
    for key, inputs in PAGE_CASES:
        page = json.loads(web_bridge.calculate_page_json(key, json.dumps(inputs)))
        if not page["ok"] or "result" in page:
            raise SystemExit("page case {} {}: {}".format(key, inputs, page))
        record = {"screen": key, "kind": "page", "inputs": inputs, "html": page["html"]}
        if page.get("check_pending"):
            checked = json.loads(web_bridge.check_page_json(key, json.dumps(inputs)))
            record["checked_html"] = checked["html"]
            record["check_status"] = checked["check_status"]
        records.append(record)
    with open(argv[0], "w", encoding="utf-8") as handle:
        json.dump({"novalang": version, "cases": records}, handle)
    rejected = sum(1 for record in records if "canonical" in record and "\"ok\": false" in record["canonical"])
    print("{} cases on CPython (NovaLang {}), {} of them rejected inputs".format(len(records), version, rejected))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
