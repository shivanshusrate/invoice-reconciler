"""Reconcile invoice and payment CSVs into a reviewable JSON report."""

import argparse
import csv
import json
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Callable, Iterator, TypeVar

CENT = Decimal("0.01")
ZERO = Decimal("0.00")
Row = dict[str, str]
T = TypeVar("T")


@dataclass(frozen=True)
class Invoice:
    invoice_id: str
    issued_on: date
    due_on: date
    amount: Decimal

    @classmethod
    def from_row(cls, row: Row) -> "Invoice":
        issued = date.fromisoformat(row["issued_on"])
        due = date.fromisoformat(row["due_on"])
        if due < issued:
            raise ValueError("due date comes before issue date")
        return cls(row["invoice_id"], issued, due, money(row["amount"]))


@dataclass(frozen=True)
class Payment:
    payment_id: str
    invoice_id: str
    booked_on: date
    amount: Decimal

    @classmethod
    def from_row(cls, row: Row) -> "Payment":
        return cls(
            row["payment_id"], row["invoice_id"],
            date.fromisoformat(row["booked_on"]), money(row["amount"]),
        )


@dataclass(frozen=True)
class InvoiceBalance:
    invoice: Invoice
    paid: Decimal

    @property
    def outstanding(self) -> Decimal:
        return self.invoice.amount - self.paid

    @property
    def status(self) -> str:
        if self.outstanding < ZERO:
            return "overpaid"
        if self.outstanding == ZERO:
            return "paid"
        return "partial" if self.paid else "unpaid"

    def report_row(self, as_of: date) -> dict:
        return {
            "invoice_id": self.invoice.invoice_id,
            "due_on": self.invoice.due_on.isoformat(),
            "invoiced": str(self.invoice.amount),
            "paid": str(self.paid),
            "outstanding": str(self.outstanding),
            "status": self.status,
            "overdue": self.outstanding > ZERO and self.invoice.due_on < as_of,
        }


def money(value: str) -> Decimal:
    """Reject fractions of a cent instead of silently rounding them."""
    try:
        amount = Decimal(value)
        if not amount.is_finite() or amount <= ZERO:
            raise ValueError("amount must be positive and finite")
        cents = amount.quantize(CENT)
    except InvalidOperation as error:
        raise ValueError(f"invalid amount: {value!r}") from error
    if amount != cents:
        raise ValueError("amount cannot have fractions of a cent")
    return cents


def read_records(
    path: Path, fields: set[str], id_field: str, parse: Callable[[Row], T],
) -> Iterator[T]:
    seen = set()
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        header = reader.fieldnames or []
        if len(set(header)) != len(header):
            raise ValueError(f"{path}: duplicate column name")
        if missing := fields - set(header):
            raise ValueError(f"{path}: missing columns: {', '.join(sorted(missing))}")
        for raw in reader:
            try:
                if None in raw:
                    raise ValueError("row has too many columns")
                row = {name: (raw[name] or "").strip() for name in fields}
                if any(not value for value in row.values()):
                    raise ValueError("required fields cannot be blank")
                identifier = row[id_field]
                if identifier in seen:
                    raise ValueError(f"duplicate {id_field}: {identifier}")
                record = parse(row)
            except ValueError as error:
                raise ValueError(f"{path}:{reader.line_num}: {error}") from error
            seen.add(identifier)
            yield record


INVOICE_FIELDS = {"invoice_id", "issued_on", "due_on", "amount"}
PAYMENT_FIELDS = {"payment_id", "invoice_id", "booked_on", "amount"}


def reconcile(invoices: list[Invoice], payments: list[Payment], as_of: date) -> dict:
    tracked = {item.invoice_id: item for item in invoices if item.issued_on <= as_of}
    paid = dict.fromkeys(tracked, ZERO)
    exceptions = []
    for payment in payments:
        if payment.booked_on > as_of:
            continue
        if payment.invoice_id not in tracked:
            exceptions.append({
                "payment_id": payment.payment_id,
                "invoice_id": payment.invoice_id,
                "amount": str(payment.amount),
                "reason": "invoice_not_in_scope",
            })
            continue
        paid[payment.invoice_id] += payment.amount

    balances = [InvoiceBalance(tracked[key], paid[key]) for key in sorted(tracked)]
    # Overpayment on one invoice never cancels debt on a different invoice.
    receivable = sum((max(ZERO, balance.outstanding) for balance in balances), ZERO)
    credit = sum((max(ZERO, -balance.outstanding) for balance in balances), ZERO)
    return {
        "as_of": as_of.isoformat(),
        "receivable": str(receivable),
        "unapplied_credit": str(credit),
        "invoices": [balance.report_row(as_of) for balance in balances],
        "payment_exceptions": sorted(exceptions, key=lambda row: row["payment_id"]),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("invoices", type=Path)
    parser.add_argument("payments", type=Path)
    parser.add_argument("--as-of", required=True, type=date.fromisoformat, metavar="YYYY-MM-DD")
    args = parser.parse_args()

    try:
        invoices = list(read_records(args.invoices, INVOICE_FIELDS, "invoice_id", Invoice.from_row))
        payments = list(read_records(args.payments, PAYMENT_FIELDS, "payment_id", Payment.from_row))
        report = reconcile(invoices, payments, args.as_of)
    except (OSError, ValueError, csv.Error) as error:
        parser.exit(2, f"error: {error}\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
