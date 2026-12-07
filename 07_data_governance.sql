-- Data governance checks. Each block below starts with a check label and returns the failing rows.

-- CHECK: invoices with no approver recorded
SELECT invoice_id AS record_id FROM invoices WHERE approved_by IS NULL;

-- CHECK: payment dated before the invoice date
SELECT invoice_id AS record_id FROM invoices WHERE julianday(payment_date) < julianday(invoice_date);

-- CHECK: vendors with no bank account on file
SELECT vendor_id AS record_id FROM vendors WHERE bank_account IS NULL;

-- CHECK: duplicate vendor records (same name after trimming and ignoring case)
SELECT a.vendor_id AS record_id
FROM vendors a
JOIN vendors b
  ON LOWER(TRIM(a.vendor_name)) = LOWER(TRIM(b.vendor_name)) AND a.vendor_id > b.vendor_id;
