#!/usr/bin/env python3
"""One command: python3 agent.py --customer C001 --message "I want to return order O1001"

--customer takes a customer ID (C001) or a guest email. Prints the reply and any action taken.
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from support.agent import MissingKey, handle  # noqa: E402
from support.store import DEFAULT_DB, Store  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description="Apparel store customer-support agent")
    ap.add_argument("--customer", "--email", "--identity", dest="identity", help="customer ID or guest email")
    ap.add_argument("--message", "-m", help="the customer's message")
    ap.add_argument("--json", action="store_true", help="print machine-readable JSON")
    ap.add_argument("--reset", action="store_true", help="delete saved state and exit")
    a = ap.parse_args()

    if a.reset:
        path = os.environ.get("SUPPORT_STATE_DB") or DEFAULT_DB
        if os.path.exists(path):
            os.remove(path)
        print("State cleared: %s" % path)
        return 0
    if not a.identity or a.message is None:
        ap.error("--customer and --message are required")
    try:
        out = handle(a.identity, a.message, Store())
    except MissingKey as e:
        print("ERROR: %s No action was taken." % e, file=sys.stderr)
        return 2

    if a.json:
        print(json.dumps(out, indent=2))
        return 0
    print("REPLY:\n%s\n" % out["reply"])
    print("ACTIONS:")
    if not out["actions"]:
        print("- none")
    for x in out["actions"]:
        print("- %s | order %s%s%s | reason %s | ref %s" % (
            x["type"], x["order_id"] or "-", (" item %s" % x["line_id"]) if x["line_id"] else "",
            (" | $%.2f" % x["amount"]) if x["amount"] else "", x["reason_code"], x["reference"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
