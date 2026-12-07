-- Control: vendor master integrity
-- Flags vendors that share a bank account with another vendor.
SELECT vendor_id AS record_id, vendor_id, bank_account
FROM vendors
WHERE bank_account IS NOT NULL
  AND bank_account IN (
      SELECT bank_account FROM vendors
      WHERE bank_account IS NOT NULL
      GROUP BY bank_account HAVING COUNT(*) > 1);
