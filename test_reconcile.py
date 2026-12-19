from datetime import date
from decimal import Decimal
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from reconcile import Invoice, Payment, PAYMENT_FIELDS, money, read_records, reconcile

ROOT = Path(__file__).resolve().parent


class ReconciliationTests(unittest.TestCase):
    def test_decimal_installments_clear_invoice(self):
        day = date(2026, 7, 1)
        invoice = Invoice("INV-1", day, day, money("0.30"))
        payments = [
            Payment("P1", "INV-1", day, money("0.10")),
            Payment("P2", "INV-1", day, money("0.20")),
        ]
        result = reconcile([invoice], payments, day)
        self.assertEqual(result["invoices"][0]["status"], "paid")
        self.assertEqual(Decimal(result["receivable"]), Decimal("0.00"))

    def test_rejects_invalid_money(self):
        for value in ("NaN", "Infinity", "-1.00", "0.001", "bad"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                money(value)

    def test_duplicate_payments_fail_with_source_location(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "payments.csv"
            path.write_text(
                "payment_id,invoice_id,booked_on,amount\n"
                "P1,INV-1,2026-07-01,0.20\n"
                "P1,INV-1,2026-07-01,0.20\n",
                encoding="utf-8",
            )
            with self.assertRaisesRegex(ValueError, r"payments.csv:3: duplicate payment_id"):
                list(read_records(path, PAYMENT_FIELDS, "payment_id", Payment.from_row))

    def test_example_through_cli(self):
        execution = subprocess.run(
            [sys.executable, "reconcile.py", "invoices.csv", "payments.csv",
             "--as-of", "2026-07-08"],
            cwd=ROOT, capture_output=True, text=True, check=True,
        )
        report = json.loads(execution.stdout)
        self.assertEqual(report["receivable"], "900.00")
        self.assertEqual(report["unapplied_credit"], "25.00")
        self.assertEqual(len(report["payment_exceptions"]), 1)
        self.assertEqual(
            [item["status"] for item in report["invoices"]],
            ["paid", "partial", "overpaid", "unpaid"],
        )
        self.assertTrue(report["invoices"][-1]["overdue"])
        self.assertFalse(report["invoices"][0]["overdue"])


if __name__ == "__main__":
    unittest.main()
