-- Control: segregation of duties
-- Flags invoices approved by the same user who created the vendor record.
SELECT i.invoice_id AS record_id, i.vendor_id, i.amount
FROM invoices i
JOIN vendors v ON v.vendor_id = i.vendor_id
WHERE i.approved_by = v.created_by;
