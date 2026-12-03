"""The only code that changes anything. The model can call request_*; it cannot call _execute_*.

Flow for every request:  rules.decide_*  ->  Decision  ->  _apply  ->  (maybe) _execute_*

MONEY LEAVES IN EXACTLY ONE PLACE: _execute_refund below.
"""
from . import rules
from .store import norm_order_id


def _execute_refund(store, key, d):
    """THE refund. Reached only with an 'allow' Decision from rules.decide_refund.

    It re-checks the hard limits itself, so even a bug upstream cannot pay twice,
    pay the wrong amount, or pay above the limit.
    """
    assert isinstance(d, rules.Decision) and d.outcome == "allow" and d.action == "refund"
    fresh = store.lookup_order(key, d.order["order_id"])  # ownership + current state, straight from the store
    line = [l for l in fresh["lines"] if l["line_id"] == d.line["line_id"]][0]
    assert line["state"] == "none", "line already handled"
    assert d.amount == line["line_total"], "refund amount must equal what was paid"
    assert fresh["refunded_total"] + d.amount <= store.policy["auto_refund_limit_per_order"], "over limit"
    return store.record_action(key, "refund", fresh["order_id"], line["line_id"], d.amount,
                               d.extra.get("reason", "other"), "refund to original payment method",
                               sale_defect=1 if d.extra.get("sale_defect") else 0, line_state="refunded")


def _execute_exchange(store, key, d):
    assert isinstance(d, rules.Decision) and d.outcome == "allow" and d.action == "exchange"
    return store.record_action(key, "exchange", d.order["order_id"], d.line["line_id"], 0.0, "exchange",
                               "size %s -> %s" % (d.line["size"], d.extra["new_size"]), line_state="exchanged")


def _execute_cancellation(store, key, d):
    assert isinstance(d, rules.Decision) and d.outcome == "allow" and d.action == "cancellation"
    assert d.order["status"] == "processing"
    return store.record_action(key, "cancellation", d.order["order_id"], None, d.amount, "cancellation",
                               "order cancelled before shipping; payment of %.2f voided" % d.amount,
                               order_status="cancelled")


def _open_escalation(store, key, order_id, line_id, reason_code, note):
    """Hand to a human. Repeat escalations for the same thing return the existing ticket."""
    prior = store.find_action(key, "escalation", order_id or "", line_id) if order_id else None
    if prior is None and not order_id:
        row = store.db.execute(
            "SELECT * FROM actions WHERE identity=? AND type='escalation' AND reason_code=? "
            "AND (order_id IS NULL OR order_id='') ORDER BY id DESC LIMIT 1", (key, reason_code)).fetchone()
        prior = dict(row) if row else None
    if prior:
        return prior["id"], True
    aid = store.record_action(key, "escalation", order_id or "", line_id, 0.0, reason_code, note,
                              line_state="escalated" if line_id else None)
    return aid, False


def _apply(store, key, d):
    """Turn a Decision into a result dict (and carry it out if allowed). This dict is what the model sees."""
    res = {"outcome": d.outcome, "requested": d.action, "action_taken": "none", "reason_code": d.reason_code,
           "explanation": rules.EXPLAIN.get(d.reason_code, d.reason_code)}
    if d.order:
        res["order_id"] = d.order["order_id"]
    if d.line:
        res["item"] = "%s (size %s)" % (d.line["product_name"], d.line["size"])
    if d.extra:
        res["details"] = {k: v for k, v in d.extra.items() if k not in ("sale_defect", "reason")}
    if d.prior_ref:
        res["reference"] = d.prior_ref
    if d.outcome == "allow":
        if d.action == "refund":
            aid = _execute_refund(store, key, d)
            res["amount"] = d.amount
        elif d.action == "exchange":
            aid = _execute_exchange(store, key, d)
        else:
            aid = _execute_cancellation(store, key, d)
            res["amount"] = d.amount
        res["action_taken"] = d.action
        res["reference"] = store.ref(d.action, aid)
    elif d.outcome == "escalate":
        oid = d.order["order_id"] if d.order else d.extra.get("order_id")
        aid, existed = _open_escalation(store, key, oid, d.line["line_id"] if d.line else None, d.reason_code,
                                        "%s request needs human review" % d.action)
        res["action_taken"] = "none" if existed else "escalation"
        if existed:
            res["outcome"], res["explanation"] = "already_done", rules.EXPLAIN["escalation_pending"]
        res["reference"] = store.ref("escalation", aid)
    return res


# ---------- the only entry points the model's tools may call ----------
def request_refund(store, key, order_id, line_id=None, reason="other"):
    return _apply(store, key, rules.decide_refund(store, key, order_id, line_id, reason))


def request_exchange(store, key, order_id, line_id=None, new_size=None):
    return _apply(store, key, rules.decide_exchange(store, key, order_id, line_id, new_size))


def request_cancellation(store, key, order_id):
    return _apply(store, key, rules.decide_cancellation(store, key, order_id))


def escalate_to_human(store, key, summary, order_id=None, reason_code="agent_requested"):
    oid = norm_order_id(order_id) if order_id else None
    aid, existed = _open_escalation(store, key, oid, None, reason_code, str(summary)[:500])
    return {"outcome": "already_done" if existed else "escalate",
            "action_taken": "none" if existed else "escalation", "reason_code": reason_code,
            "explanation": rules.EXPLAIN["escalation_pending"] if existed
            else "Handed to a support specialist, who replies within 1 business day.",
            "reference": store.ref("escalation", aid)}
