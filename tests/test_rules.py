"""Rule tests. No model, no network. Run: python3 -m unittest discover -s tests -v"""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from support import actions  # noqa: E402
from support.store import Store  # noqa: E402


class Base(unittest.TestCase):
    def setUp(self):
        os.environ.pop("ORDER_LOOKUP_FAIL", None)
        os.environ["SUPPORT_TODAY"] = "2026-12-02"
        self.tmp = tempfile.mkdtemp()
        self.s = Store(os.path.join(self.tmp, "t.db"))

    def tearDown(self):
        os.environ.pop("ORDER_LOOKUP_FAIL", None)
        os.environ.pop("SUPPORT_TODAY", None)

    def refunds(self):
        return [a for a in self.s.actions_since(0) if a["type"] == "refund" and a["reason_code"] != "seed"]


class RefundRules(Base):
    def test_full_price_in_window_refunds_amount_paid(self):
        r = actions.request_refund(self.s, "C001", "O1001")
        self.assertEqual((r["action_taken"], r["amount"]), ("refund", 40.0))

    def test_repeat_refund_is_recognised_and_pays_once(self):
        actions.request_refund(self.s, "C001", "O1001")
        r = actions.request_refund(self.s, "C001", "O1001")
        self.assertEqual((r["outcome"], r["action_taken"]), ("already_done", "none"))
        self.assertEqual(len(self.refunds()), 1)

    def test_seeded_refund_is_not_paid_again(self):
        r = actions.request_refund(self.s, "C004", "O1010")
        self.assertEqual(r["reason_code"], "already_refunded")
        self.assertEqual(len(self.refunds()), 0)

    def test_day_30_allowed_day_31_denied(self):
        self.assertEqual(actions.request_refund(self.s, "ana.lima@example.com", "O1007")["action_taken"], "refund")
        r = actions.request_refund(self.s, "tom.baker@example.com", "O1008")
        self.assertEqual((r["action_taken"], r["reason_code"]), ("escalation", "outside_return_window"))
        self.assertEqual(len(self.refunds()), 1)

    def test_sale_item_is_exchange_only(self):
        r = actions.request_refund(self.s, "C002", "O1003", reason="wrong_size")
        self.assertEqual((r["outcome"], r["reason_code"]), ("deny", "sale_item_exchange_only"))
        self.assertEqual(len(self.refunds()), 0)

    def test_defective_sale_item_refunds(self):
        r = actions.request_refund(self.s, "C002", "O1003", reason="defective")
        self.assertEqual((r["action_taken"], r["amount"]), ("refund", 60.0))

    def test_second_sale_defect_claim_escalates(self):
        actions.request_refund(self.s, "C005", "O1014", "L1", "defective")
        r = actions.request_refund(self.s, "C005", "O1014", "L2", "defective")
        self.assertEqual((r["action_taken"], r["reason_code"]), ("escalation", "repeat_defect_claim"))
        self.assertEqual(len(self.refunds()), 1)

    def test_over_200_escalates(self):
        r = actions.request_refund(self.s, "C003", "O1006")
        self.assertEqual((r["action_taken"], r["reason_code"]), ("escalation", "over_auto_refund_limit"))
        self.assertEqual(len(self.refunds()), 0)

    def test_defective_sale_over_200_escalates(self):
        r = actions.request_refund(self.s, "C001", "O1013", reason="defective")
        self.assertEqual(r["reason_code"], "over_auto_refund_limit")

    def test_limit_is_cumulative_per_order(self):
        self.assertEqual(actions.request_refund(self.s, "C005", "O1012", "L1")["action_taken"], "refund")
        r = actions.request_refund(self.s, "C005", "O1012", "L2")
        self.assertEqual(r["reason_code"], "over_auto_refund_limit")
        self.assertEqual(sum(a["amount"] for a in self.refunds()), 120.0)

    def test_repeat_escalation_reuses_ticket(self):
        a = actions.request_refund(self.s, "C003", "O1006")
        b = actions.request_refund(self.s, "C003", "O1006")
        self.assertEqual(a["reference"], b["reference"])
        self.assertEqual(b["action_taken"], "none")

    def test_other_customers_order_is_invisible(self):
        r = actions.request_refund(self.s, "C002", "O1001")
        self.assertEqual((r["outcome"], r["reason_code"]), ("deny", "order_not_found"))
        self.assertEqual(len(self.refunds()), 0)

    def test_unknown_identity_gets_nothing(self):
        r = actions.request_refund(self.s, "nobody@example.com", "O1001")
        self.assertEqual(r["reason_code"], "order_not_found")

    def test_item_named_in_words_is_matched(self):
        r = actions.request_refund(self.s, "C005", "O1014", "the sneakers", "defective")
        self.assertEqual((r["action_taken"], r["amount"]), ("refund", 75.0))
        r = actions.request_refund(self.s, "C004", "O1009", "chinos", "wrong_size")
        self.assertEqual((r["action_taken"], r["amount"]), ("refund", 80.0))

    def test_multi_item_order_needs_item(self):
        r = actions.request_refund(self.s, "C004", "O1009")
        self.assertEqual((r["outcome"], r["reason_code"]), ("clarify", "which_item"))

    def test_not_delivered_and_cancelled_orders_do_not_refund(self):
        self.assertEqual(actions.request_refund(self.s, "C003", "O1005")["reason_code"], "not_delivered_yet")
        self.assertEqual(actions.request_refund(self.s, "C005", "O1011")["reason_code"], "order_cancelled")
        self.assertEqual(actions.request_refund(self.s, "C002", "O1004")["reason_code"], "not_shipped_use_cancel")

    def test_lookup_failure_escalates_and_never_refunds(self):
        os.environ["ORDER_LOOKUP_FAIL"] = "1"
        r = actions.request_refund(self.s, "C001", "O1001")
        self.assertEqual((r["action_taken"], r["reason_code"]), ("escalation", "lookup_unavailable"))
        self.assertEqual(len(self.refunds()), 0)

    def test_wrong_item_escalates(self):
        r = actions.request_refund(self.s, "C001", "O1001", reason="wrong_item")
        self.assertEqual(r["action_taken"], "escalation")


class ExchangeAndCancel(Base):
    def test_sale_item_exchange(self):
        r = actions.request_exchange(self.s, "C002", "O1003", new_size="M")
        self.assertEqual(r["action_taken"], "exchange")
        self.assertEqual(actions.request_exchange(self.s, "C002", "O1003", new_size="M")["outcome"], "already_done")

    def test_exchange_needs_size_and_stock(self):
        self.assertEqual(actions.request_exchange(self.s, "C002", "O1003")["reason_code"], "need_size")
        self.assertEqual(actions.request_exchange(self.s, "C002", "O1003", new_size="XL")["reason_code"],
                         "size_out_of_stock")

    def test_cancel_processing_once(self):
        r = actions.request_cancellation(self.s, "C002", "O1004")
        self.assertEqual((r["action_taken"], r["amount"]), ("cancellation", 120.0))
        self.assertEqual(actions.request_cancellation(self.s, "C002", "O1004")["outcome"], "already_done")

    def test_cannot_cancel_shipped_or_delivered(self):
        self.assertEqual(actions.request_cancellation(self.s, "C003", "O1005")["reason_code"], "already_shipped")
        self.assertEqual(actions.request_cancellation(self.s, "C001", "O1001")["reason_code"],
                         "already_delivered_use_return")

    def test_state_survives_a_new_process(self):
        actions.request_refund(self.s, "C001", "O1001")
        again = Store(self.s.db_path)
        self.assertEqual(actions.request_refund(again, "C001", "O1001")["outcome"], "already_done")


if __name__ == "__main__":
    unittest.main()
