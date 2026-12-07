-- Control: split invoices to avoid the approval limit
-- Flags invoices that are individually under the limit but, together with another invoice
-- from the same vendor within 2 days, exceed it. Both invoices must be at least 30% of the limit
-- and both must have been approved by junior approvers (i.e. senior review was avoided).
-- Tuning history: v1 (3-day window, no junior-approver condition) flagged 601 invoices at 8.7% precision;
-- v2 added the 30% rule on both invoices (503 flagged, 10.3%); v3 (this file) added the junior-approver
-- condition and the 2-day window. Thresholds were tuned on this same synthetic data, so treat the
-- resulting precision as optimistic.
SELECT DISTINCT a.invoice_id AS record_id, a.vendor_id, a.amount
FROM invoices a
JOIN invoices b
  ON a.vendor_id = b.vendor_id
 AND a.invoice_id <> b.invoice_id
 AND ABS(julianday(a.invoice_date) - julianday(b.invoice_date)) <= 2
JOIN users ua ON ua.user_id = a.approved_by AND ua.role = 'junior_approver'
JOIN users ub ON ub.user_id = b.approved_by AND ub.role = 'junior_approver'
WHERE a.amount < :limit
  AND b.amount < :limit
  AND a.amount >= 0.3 * :limit
  AND b.amount >= 0.3 * :limit
  AND a.amount + b.amount > :limit;
