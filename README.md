# Invoice Reconciler

A Python command-line tool for a month-end accounts receivable check. It joins an
invoice register and payment export by invoice ID, totals installments, and lists
payments an analyst needs to investigate. All sample records are synthetic.

## Run the example

Requires Python 3.10 or newer, with no third-party packages.

```sh
python reconcile.py invoices.csv payments.csv --as-of 2026-07-08
python -m unittest -v
```

The JSON report shows **900.00** receivable, **25.00** unapplied credit, and one
payment exception. `INV-1004` is unpaid at the cutoff; its payment arrives the
next day. Redirect output to a file to keep a copy for review.

## Input format

- `invoices.csv`: `invoice_id,issued_on,due_on,amount`
- `payments.csv`: `payment_id,invoice_id,booked_on,amount`

Dates use ISO format (`YYYY-MM-DD`). Amounts are positive, with at most two
fractional digits of value, in a single currency. Duplicate invoice or payment
IDs and invalid rows stop the run with an error instead of producing a partial
report.

## Design decisions

- Money uses `Decimal` so splits such as 0.10 + 0.20 reconcile exactly.
- Invoices issued and payments booked after the cutoff do not affect the report.
- A balance becomes overdue the day after its due date. Overpayments are kept
  separate from receivables rather than offset against unrelated invoices.
- A payment with no invoice in scope is reported as an exception; the tool does
  not guess from the amount or attempt to post anything to a ledger.

This is a portfolio example, not an accounting system. It does not handle taxes,
currency conversion, refunds, credit notes, or export authentication.
