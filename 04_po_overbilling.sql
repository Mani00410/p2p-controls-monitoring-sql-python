-- Control: three-way match (invoice vs purchase order)
-- Flags invoices more than 10% above the purchase order amount.
SELECT invoice_id AS record_id, vendor_id, amount
FROM invoices
WHERE amount > po_amount * 1.10;
