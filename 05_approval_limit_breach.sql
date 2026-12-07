-- Control: approval authority
-- Flags invoices above the limit that were not approved by a senior approver.
SELECT i.invoice_id AS record_id, i.vendor_id, i.amount
FROM invoices i
JOIN users u ON u.user_id = i.approved_by
WHERE i.amount > :limit
  AND u.role <> 'senior_approver';
