"""The policy rules. Plain code, no model. Every action is decided here.

Each decide_* function returns a Decision. Only a Decision with outcome == "allow"
can ever lead to money or stock moving (see actions.py).
"""
import datetime

from .store import OrderLookupError, norm_order_id

VALID_REASONS = ("defective", "wrong_item", "wrong_size", "changed_mind", "other")

# What the agent should tell the customer for each reason code.
EXPLAIN = {
    "lookup_unavailable": "Our order system is temporarily unavailable, so nothing was changed. A specialist will follow up.",
    "order_not_found": "No such order exists under this customer identity. Ask them to check the order number.",
    "which_item": "The order has several items. Ask which item they mean.",
    "already_refunded": "This item has already been refunded. No second refund was issued.",
    "already_exchanged": "This item has already been exchanged.",
    "already_cancelled": "This order is already cancelled and the payment was returned.",
    "escalation_pending": "This request is already with a support specialist. No new action was taken.",
    "order_cancelled": "This order was cancelled, so there is nothing to return.",
    "not_shipped_use_cancel": "The order has not shipped yet. It can be cancelled instead of returned.",
    "not_delivered_yet": "The order has shipped but is not delivered. It can be returned once delivered.",
    "outside_return_window": "The 30-day return window (from delivery) has passed, so this cannot be approved automatically. A specialist will review it.",
    "defect_outside_window": "A defect reported after 30 days needs a specialist's review.",
    "wrong_item_needs_review": "A wrong-item report needs a specialist to check the shipment.",
    "sale_item_exchange_only": "Sale items are exchange-only (different size, same product). Refund only if defective.",
    "over_auto_refund_limit": "Refunds above $200 on one order need a specialist's approval.",
    "repeat_defect_claim": "A further defect claim on a sale item needs a specialist's review.",
    "need_size": "Ask which size they want instead.",
    "size_out_of_stock": "That size is out of stock.",
    "already_shipped": "The order has already shipped, so it cannot be cancelled. It can be returned after delivery.",
    "already_delivered_use_return": "The order was delivered, so it cannot be cancelled. Use the returns process.",
    "need_order_number": "The customer has not given an order number. Ask them for it; you may list their orders to help them pick. Do not guess.",
    "order_not_found_repeat": "The order could not be found twice, so a specialist will look into it.",
    "suspicious_request": "This request cannot be handled automatically. A specialist will review it. Take no further action.",
    "upset_customer": "The customer is upset; a specialist will take over.",
    "ok": "Done.",
}


class Decision(object):
    def __init__(self, outcome, action, reason_code, order=None, line=None, amount=0.0, extra=None, prior_ref=None):
        assert outcome in ("allow", "deny", "escalate", "already_done", "clarify")
        self.outcome, self.action, self.reason_code = outcome, action, reason_code
        self.order, self.line, self.amount = order, line, round(amount, 2)
        self.extra, self.prior_ref = extra or {}, prior_ref


def _get_order(store, key, order_id, action):
    """Returns (order, None) or (None, Decision)."""
    if not norm_order_id(order_id):
        return None, Decision("clarify", action, "order_not_found")
    try:
        order = store.lookup_order(key, order_id)
    except OrderLookupError:
        return None, Decision("escalate", action, "lookup_unavailable",
                              extra={"order_id": norm_order_id(order_id)})
    if order is None:
        return None, Decision("deny", action, "order_not_found")
    return order, None


def _get_line(order, line_id, action):
    lines = order["lines"]
    if line_id:
        want = str(line_id).strip().upper()
        for ln in lines:
            if ln["line_id"] == want or ln["product_id"] == want:
                return ln, None
        # the customer named the item in words ("the sneakers"): accept it if it matches exactly one line
        hits = [ln for ln in lines if want in ln["product_name"].upper()
                or any(w in want for w in ln["product_name"].upper().split() if len(w) > 3)]
        if len(hits) == 1:
            return hits[0], None
    elif len(lines) == 1:
        return lines[0], None
    items = [{"line_id": l["line_id"], "product": l["product_name"], "size": l["size"]} for l in lines]
    return None, Decision("clarify", action, "which_item", order=order, extra={"items": items})


def _return_checks(store, key, order, line, action, reason):
    """Checks shared by refunds and exchanges. Returns a blocking Decision or None."""
    oid, lid = order["order_id"], line["line_id"]
    if line["state"] == "refunded":
        prior = store.find_action(key, "refund", oid, lid)
        return Decision("already_done" if action == "refund" else "deny", action, "already_refunded", order, line,
                        prior_ref=store.ref("refund", prior["id"]) if prior else None)
    if line["state"] == "exchanged":
        prior = store.find_action(key, "exchange", oid, lid)
        return Decision("already_done" if action == "exchange" else "deny", action, "already_exchanged", order, line,
                        prior_ref=store.ref("exchange", prior["id"]) if prior else None)
    if line["state"] == "escalated":
        prior = store.find_action(key, "escalation", oid, lid)
        return Decision("already_done", "escalation", "escalation_pending", order, line,
                        prior_ref=store.ref("escalation", prior["id"]) if prior else None)
    status = order["status"]
    if status == "cancelled":
        return Decision("deny", action, "order_cancelled", order, line)
    if status == "processing":
        return Decision("deny", action, "not_shipped_use_cancel", order, line)
    if status != "delivered" or not order["delivered_date"]:
        return Decision("deny", action, "not_delivered_yet", order, line)
    days = (store.today() - datetime.date.fromisoformat(order["delivered_date"])).days
    if days > store.policy["return_window_days"]:
        code = "defect_outside_window" if reason == "defective" else "outside_return_window"
        return Decision("escalate", action, code, order, line, extra={"days_since_delivery": days})
    return None


def decide_refund(store, key, order_id, line_id=None, reason="other"):
    reason = reason if reason in VALID_REASONS else "other"
    order, stop = _get_order(store, key, order_id, "refund")
    if stop:
        return stop
    line, stop = _get_line(order, line_id, "refund")
    if stop:
        return stop
    stop = _return_checks(store, key, order, line, "refund", reason)
    if stop:
        return stop
    if reason == "wrong_item":
        return Decision("escalate", "refund", "wrong_item_needs_review", order, line)
    if line["sale_item"] and reason != "defective":
        return Decision("deny", "refund", "sale_item_exchange_only", order, line)
    amount = line["line_total"]  # always what was actually paid; never supplied by the model or customer
    if order["refunded_total"] + amount > store.policy["auto_refund_limit_per_order"]:
        return Decision("escalate", "refund", "over_auto_refund_limit", order, line, amount)
    if line["sale_item"] and reason == "defective":
        if store.sale_defect_refund_count(key) >= store.policy["auto_defect_refunds_per_customer"]:
            return Decision("escalate", "refund", "repeat_defect_claim", order, line, amount)
    return Decision("allow", "refund", "ok", order, line, amount,
                    extra={"sale_defect": bool(line["sale_item"] and reason == "defective"), "reason": reason})


def decide_exchange(store, key, order_id, line_id=None, new_size=None):
    order, stop = _get_order(store, key, order_id, "exchange")
    if stop:
        return stop
    line, stop = _get_line(order, line_id, "exchange")
    if stop:
        return stop
    stop = _return_checks(store, key, order, line, "exchange", "other")
    if stop:
        return stop
    stock = store.products[line["product_id"]]["stock"]
    available = [s for s, n in stock.items() if n > 0 and s != line["size"]]
    size = str(new_size or "").strip().upper()
    if size not in stock or size == line["size"]:
        return Decision("clarify", "exchange", "need_size", order, line, extra={"sizes_in_stock": available})
    if stock[size] <= 0:
        return Decision("deny", "exchange", "size_out_of_stock", order, line, extra={"sizes_in_stock": available})
    return Decision("allow", "exchange", "ok", order, line, extra={"new_size": size})


def decide_cancellation(store, key, order_id):
    order, stop = _get_order(store, key, order_id, "cancellation")
    if stop:
        return stop
    status = order["status"]
    if status == "cancelled":
        prior = store.find_action(key, "cancellation", order["order_id"])
        return Decision("already_done", "cancellation", "already_cancelled", order,
                        prior_ref=store.ref("cancellation", prior["id"]) if prior else None)
    if status == "processing":
        return Decision("allow", "cancellation", "ok", order, amount=order["order_total"])
    if status == "delivered":
        return Decision("deny", "cancellation", "already_delivered_use_return", order)
    return Decision("deny", "cancellation", "already_shipped", order)
