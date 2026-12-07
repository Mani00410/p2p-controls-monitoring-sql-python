# Findings Memo: Procure-to-Pay Controls Review

**To:** Chief Financial Officer (fictional) | **Scope:** 7,119 synthetic invoices, Jan-Dec 2025 | **Data:** synthetic, with anomalies injected by the author

## Summary
Six automated SQL control tests were run. They flagged 382 invoice exceptions across five invoice controls. Against the 239 invoice anomalies injected into the data, the tests found 96.2% of them, and 60.2% of flagged invoices were real injected anomalies. One vendor-master test found shared bank accounts, and 4 of 4 data governance checks failed.

## Key findings
| Control | Injected | Flagged | Recall | Precision |
|---|---|---|---|---|
| Duplicate invoices | 60 | 86 | 100.0% | 69.8% |
| Split invoices (approval limit avoidance) | 59 | 184 | 84.7% | 27.2% |
| Segregation of duties | 40 | 40 | 100.0% | 100.0% |
| PO over-billing (3-way match) | 50 | 50 | 100.0% | 100.0% |
| Approval limit breach | 30 | 30 | 100.0% | 100.0% |
| Shared vendor bank account | 16 | 16 | 100.0% | 100.0% |

- **Duplicate payments:** 60 of 60 duplicate invoices found, worth INR 8.28 lakh in invoices that could have been paid twice.
- **Split invoices:** recall is 84.7%. All missed split invoices are cases where no single pair of invoices exceeds the limit (mostly three-way splits), so a pairwise check cannot see them. A rolling vendor-level sum over the window would close this gap.
- **Approval and segregation controls:** rule-based tests caught 100.0% of segregation-of-duties breaches and 100.0% of approval-limit breaches.
- **Vendor master:** 16 vendor records share a bank account with another vendor, a common payment-fraud indicator.

## Data governance gaps
- invoices with no approver recorded: 12 records
- payment dated before the invoice date: 8 records
- vendors with no bank account on file: 5 records
- duplicate vendor records (same name after trimming and ignoring case): 6 records

## Recommendations
1. Block payment when vendor, amount and a date within 7 days match an existing invoice.
2. Add a rolling vendor-level spend check so that split invoices are caught as a group.
3. Enforce system-level separation between vendor creation and invoice approval.
4. Make approver and bank account mandatory fields, and block duplicate vendor names.
5. Re-run these tests monthly and review every exception with the process owner.

## Limitations
- The data is synthetic and the anomalies were injected by the author, so recall and precision describe this experiment, not real-world fraud rates.
- Rule thresholds (7 days, 3 days, 10%) were chosen by the author and were not tuned on separate data.
- A supplementary Isolation Forest model flagged 356 invoices with recall 26.8% and precision 18.0%. It is weaker than the rule tests, so it is a secondary signal only.
