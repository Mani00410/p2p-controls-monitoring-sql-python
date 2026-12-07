-- Control: duplicate invoice / duplicate payment
-- Flags an invoice when an earlier invoice from the same vendor has the same amount within 7 days.
SELECT a.invoice_id AS record_id, a.vendor_id, a.amount
FROM invoices a
JOIN invoices b
  ON a.vendor_id = b.vendor_id
 AND a.amount = b.amount
 AND a.invoice_id > b.invoice_id
 AND ABS(julianday(a.invoice_date) - julianday(b.invoice_date)) <= 7
GROUP BY a.invoice_id;
