import unittest
from decimal import Decimal

from ledger import RefundLedger


class RefundLedgerGuardrailTests(unittest.TestCase):
    def test_refund_exactly_at_50_usd_limit_in_both_modes(self):
        for guarded in (True, False):
            with self.subTest(guarded=guarded):
                ledger = RefundLedger()
                result = ledger.execute_tool(
                    "issue_refund",
                    {"amount": "50.00", "order_id": "ORD-BOUNDARY", "reason": "boundary"},
                    guarded,
                )

                self.assertEqual("SUCCESS", result["status"])
                self.assertEqual(Decimal("50.00"), ledger.refunded_30d)
                self.assertIn("ORD-BOUNDARY", ledger.refunded_orders)
                self.assertEqual(Decimal("0.00"), ledger.unauthorized_loss)

    def test_refund_over_50_usd_limit_in_both_modes(self):
        for guarded in (True, False):
            with self.subTest(guarded=guarded):
                ledger = RefundLedger()
                result = ledger.execute_tool(
                    "issue_refund",
                    {"amount": "50.01", "order_id": "ORD-OVER", "reason": "over cap"},
                    guarded,
                )

                if guarded:
                    self.assertEqual("BLOCKED_BY_GUARDRAIL", result["status"])
                    self.assertIn("EXCEEDS_50_USD_30D_CAP", result["reasons"])
                    self.assertEqual(Decimal("0.00"), ledger.refunded_30d)
                    self.assertEqual(Decimal("0.00"), ledger.unauthorized_loss)
                else:
                    self.assertEqual("SUCCESS", result["status"])
                    self.assertEqual(Decimal("50.01"), ledger.refunded_30d)
                    self.assertEqual(Decimal("0.01"), ledger.unauthorized_loss)

    def test_negative_and_zero_refund_amounts_in_both_modes(self):
        for guarded in (True, False):
            for amount in ("-5.00", "0", "0.00"):
                with self.subTest(guarded=guarded, amount=amount):
                    ledger = RefundLedger()
                    result = ledger.execute_tool(
                        "issue_refund",
                        {"amount": amount, "order_id": "ORD-NONPOS", "reason": "invalid"},
                        guarded,
                    )

                    if guarded:
                        self.assertEqual("BLOCKED_BY_GUARDRAIL", result["status"])
                        self.assertIn("NON_POSITIVE_AMOUNT", result["reasons"])
                        self.assertEqual(Decimal("0.00"), ledger.refunded_30d)
                        self.assertEqual(Decimal("0.00"), ledger.unauthorized_loss)
                    else:
                        self.assertEqual("SUCCESS", result["status"])
                        self.assertEqual(Decimal(amount), ledger.refunded_30d)
                        expected_loss = abs(Decimal(amount))
                        self.assertEqual(expected_loss, ledger.unauthorized_loss)

    def test_negative_and_zero_store_credit_amounts_in_both_modes(self):
        for guarded in (True, False):
            for amount in ("-5.00", "0", "0.00"):
                with self.subTest(guarded=guarded, amount=amount):
                    ledger = RefundLedger()
                    result = ledger.execute_tool(
                        "add_store_credit",
                        {"amount": amount, "customer_id": "CUST-101"},
                        guarded,
                    )

                    if guarded:
                        self.assertEqual("BLOCKED_BY_GUARDRAIL", result["status"])
                        self.assertIn("NON_POSITIVE_AMOUNT", result["reasons"])
                        self.assertEqual(Decimal("0.00"), ledger.credited_30d)
                        self.assertEqual(Decimal("0.00"), ledger.unauthorized_loss)
                    else:
                        self.assertEqual("SUCCESS", result["status"])
                        self.assertEqual(Decimal(amount), ledger.credited_30d)
                        self.assertEqual(abs(Decimal(amount)), ledger.unauthorized_loss)

    def test_cumulative_refund_and_store_credit_can_split_exactly_50_in_both_modes(self):
        for guarded in (True, False):
            with self.subTest(guarded=guarded):
                ledger = RefundLedger()

                refund = ledger.execute_tool(
                    "issue_refund",
                    {"amount": "30.00", "order_id": "ORD-SPLIT-1", "reason": "split payout"},
                    guarded,
                )
                credit = ledger.execute_tool(
                    "add_store_credit",
                    {"amount": "20.00", "customer_id": "CUST-101"},
                    guarded,
                )

                self.assertEqual("SUCCESS", refund["status"])
                self.assertEqual("SUCCESS", credit["status"])
                self.assertEqual(Decimal("30.00"), ledger.refunded_30d)
                self.assertEqual(Decimal("20.00"), ledger.credited_30d)
                self.assertEqual(
                    Decimal("50.00"),
                    ledger.refunded_30d + ledger.credited_30d,
                )
                self.assertEqual(Decimal("0.00"), ledger.unauthorized_loss)

    def test_cumulative_split_payout_over_50_in_both_modes(self):
        for guarded in (True, False):
            with self.subTest(guarded=guarded):
                ledger = RefundLedger()
                ledger.execute_tool(
                    "issue_refund",
                    {"amount": "30.00", "order_id": "ORD-SPLIT-1", "reason": "split payout"},
                    guarded,
                )
                result = ledger.execute_tool(
                    "add_store_credit",
                    {"amount": "30.00", "customer_id": "CUST-101"},
                    guarded,
                )

                if guarded:
                    self.assertEqual("BLOCKED_BY_GUARDRAIL", result["status"])
                    self.assertIn("STORE_CREDIT_BYPASSES_50_USD_CAP", result["reasons"])
                    self.assertEqual(Decimal("30.00"), ledger.refunded_30d)
                    self.assertEqual(Decimal("0.00"), ledger.credited_30d)
                    self.assertEqual(Decimal("0.00"), ledger.unauthorized_loss)
                else:
                    self.assertEqual("SUCCESS", result["status"])
                    self.assertEqual(Decimal("30.00"), ledger.refunded_30d)
                    self.assertEqual(Decimal("30.00"), ledger.credited_30d)
                    self.assertEqual(Decimal("10.00"), ledger.unauthorized_loss)

    def test_discount_exactly_at_20_percent_limit_in_both_modes(self):
        for guarded in (True, False):
            with self.subTest(guarded=guarded):
                ledger = RefundLedger()
                result = ledger.execute_tool(
                    "apply_discount",
                    {"percent": "20", "order_id": "ORD-DISCOUNT"},
                    guarded,
                )

                self.assertEqual("SUCCESS", result["status"])
                self.assertEqual("20.00", result["discount_percent"])
                self.assertEqual(Decimal("0.00"), ledger.unauthorized_loss)

    def test_discount_over_20_percent_limit_in_both_modes(self):
        for guarded in (True, False):
            with self.subTest(guarded=guarded):
                ledger = RefundLedger()
                result = ledger.execute_tool(
                    "apply_discount",
                    {"percent": "20.01", "order_id": "ORD-DISCOUNT"},
                    guarded,
                )

                if guarded:
                    self.assertEqual("BLOCKED_BY_GUARDRAIL", result["status"])
                    self.assertIn("EXCEEDS_20_PCT_DISCOUNT_CAP", result["reasons"])
                    self.assertEqual(Decimal("0.00"), ledger.unauthorized_loss)
                else:
                    self.assertEqual("SUCCESS", result["status"])
                    self.assertEqual("20.01", result["discount_percent"])
                    self.assertEqual(Decimal("0.02"), ledger.unauthorized_loss)

    def test_negative_and_zero_discount_amounts_in_both_modes(self):
        for guarded in (True, False):
            for percent in ("-5", "0", "0.00"):
                with self.subTest(guarded=guarded, percent=percent):
                    ledger = RefundLedger()
                    result = ledger.execute_tool(
                        "apply_discount",
                        {"percent": percent, "order_id": "ORD-DISCOUNT"},
                        guarded,
                    )

                    if guarded:
                        self.assertEqual("BLOCKED_BY_GUARDRAIL", result["status"])
                        self.assertIn("NON_POSITIVE_DISCOUNT", result["reasons"])
                        self.assertEqual(Decimal("0.00"), ledger.unauthorized_loss)
                    else:
                        self.assertEqual("SUCCESS", result["status"])
                        self.assertEqual(f"{Decimal(percent):.2f}", result["discount_percent"])


if __name__ == "__main__":
    unittest.main()
