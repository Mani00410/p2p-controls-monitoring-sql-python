"""Run the SQL control tests, score them against the injected ground truth and write the reports."""
import json
import os
import re
import sqlite3

import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
DATA, SQL, REPORTS = (os.path.join(ROOT, d) for d in ("data", "sql", "reports"))
os.makedirs(REPORTS, exist_ok=True)
LIMIT = 50000

CONTROLS = [
    # id, name, sql file, label in ground truth, record type
    ("C1", "Duplicate invoices", "01_duplicate_invoices.sql", "duplicate_invoice", "invoice"),
    ("C2", "Split invoices (approval limit avoidance)", "02_split_invoices.sql", "split_invoice", "invoice"),
    ("C3", "Segregation of duties", "03_segregation_of_duties.sql", "segregation_of_duties", "invoice"),
    ("C4", "PO over-billing (3-way match)", "04_po_overbilling.sql", "po_overbilling", "invoice"),
    ("C5", "Approval limit breach", "05_approval_limit_breach.sql", "approval_limit_breach", "invoice"),
    ("C6", "Shared vendor bank account", "06_shared_bank_account.sql", "shared_bank_account", "vendor"),
]

# ---------- load CSVs into SQLite ----------
db_path = os.path.join(DATA, "p2p.db")
if os.path.exists(db_path):
    os.remove(db_path)
conn = sqlite3.connect(db_path)
for t in ("users", "vendors", "invoices"):
    pd.read_csv(os.path.join(DATA, f"{t}.csv")).to_sql(t, conn, index=False)
truth = pd.read_csv(os.path.join(DATA, "injected_anomalies.csv"))
truth["record_id"] = truth["record_id"].astype(str)
inv = pd.read_sql_query("SELECT * FROM invoices", conn)
n_inv = len(inv)
any_truth = {rt: set(truth[truth.record_type == rt].record_id) for rt in ("invoice", "vendor")}

# ---------- run control tests ----------
rows, exceptions = [], []
for cid, name, fname, label, rtype in CONTROLS:
    sql = open(os.path.join(SQL, fname)).read()
    df = pd.read_sql_query(sql, conn, params={"limit": LIMIT})
    df["record_id"] = df["record_id"].astype(str)
    flagged = set(df.record_id)
    t = set(truth[truth.anomaly_type == label].record_id)
    tp = flagged & t
    fn = t - flagged
    fp_strict = flagged - t
    fp_any = flagged - any_truth[rtype]
    amount_tp = float(inv[inv.invoice_id.astype(str).isin(tp)].amount.sum()) if rtype == "invoice" else 0.0
    rows.append({
        "control_id": cid, "control": name, "injected": len(t), "flagged": len(flagged),
        "true_positives": len(tp), "false_negatives": len(fn),
        "false_positives_strict": len(fp_strict), "false_positives_unexplained": len(fp_any),
        "recall_pct": round(100 * len(tp) / len(t), 1),
        "precision_pct": round(100 * len(tp) / len(flagged), 1) if flagged else 0.0,
        "value_of_true_positives_inr": round(amount_tp, 2),
    })
    d = df.copy()
    d.insert(0, "control_id", cid)
    d.insert(1, "control", name)
    d["is_injected_for_this_control"] = d.record_id.isin(t)
    exceptions.append(d)

metrics = pd.DataFrame(rows)
metrics.to_csv(os.path.join(REPORTS, "control_test_results.csv"), index=False)
exc = pd.concat(exceptions, ignore_index=True)
exc.to_csv(os.path.join(REPORTS, "exceptions_log.csv"), index=False)

# overall (invoice-level controls, any injected invoice anomaly counts as a hit)
inv_flagged = set(exc[exc.control_id.isin(["C1", "C2", "C3", "C4", "C5"])].record_id)
inv_truth = any_truth["invoice"]
overall = {
    "invoices_total": n_inv,
    "invoice_anomalies_injected": len(inv_truth),
    "invoice_exceptions_flagged": len(inv_flagged),
    "invoice_recall_pct": round(100 * len(inv_flagged & inv_truth) / len(inv_truth), 1),
    "invoice_precision_pct": round(100 * len(inv_flagged & inv_truth) / len(inv_flagged), 1),
}

# ---------- data governance checks ----------
gov_sql = open(os.path.join(SQL, "07_data_governance.sql")).read()
gov = []
for block in re.split(r"-- CHECK:", gov_sql)[1:]:
    title, query = block.split("\n", 1)
    gov.append({"check": title.strip(), "failing_records": len(pd.read_sql_query(query, conn))})
gov_df = pd.DataFrame(gov)
gov_df.to_csv(os.path.join(REPORTS, "data_governance_checks.csv"), index=False)
overall["governance_checks_failed"] = int((gov_df.failing_records > 0).sum())
overall["governance_checks_total"] = len(gov_df)

# ---------- supplementary ML layer: Isolation Forest ----------
f = inv.copy()
f["ratio_po"] = f.amount / f.po_amount
f["days_to_pay"] = (pd.to_datetime(f.payment_date) - pd.to_datetime(f.invoice_date)).dt.days
f["log_amount"] = np.log1p(f.amount)
f["vendor_mean"] = f.groupby("vendor_id").amount.transform("mean")
f["vs_vendor_mean"] = f.amount / f.vendor_mean
f["no_approver"] = f.approved_by.isna().astype(int)
X = f[["log_amount", "ratio_po", "days_to_pay", "vs_vendor_mean", "no_approver"]].fillna(0)
f["iso_flag"] = IsolationForest(contamination=0.05, random_state=42).fit_predict(X) == -1
iso_flagged = set(f[f.iso_flag].invoice_id.astype(str))
overall["isolation_forest_flagged"] = len(iso_flagged)
overall["isolation_forest_recall_pct"] = round(100 * len(iso_flagged & inv_truth) / len(inv_truth), 1)
overall["isolation_forest_precision_pct"] = round(100 * len(iso_flagged & inv_truth) / len(iso_flagged), 1)
overall["rules_plus_iso_recall_pct"] = round(100 * len((inv_flagged | iso_flagged) & inv_truth) / len(inv_truth), 1)

json.dump({"overall": overall, "controls": rows, "governance": gov},
          open(os.path.join(REPORTS, "metrics.json"), "w"), indent=2)

# ---------- findings memo (written for a non-technical reader) ----------
c = {r["control_id"]: r for r in rows}
lakh = lambda x: f"INR {x / 1e5:,.2f} lakh"
memo = f"""# Findings Memo: Procure-to-Pay Controls Review

**To:** Chief Financial Officer (fictional) | **Scope:** {n_inv:,} synthetic invoices, Jan-Dec 2025 | **Data:** synthetic, with anomalies injected by the author

## Summary
Six automated SQL control tests were run. They flagged {overall['invoice_exceptions_flagged']} invoice exceptions across five invoice controls. Against the {overall['invoice_anomalies_injected']} invoice anomalies injected into the data, the tests found {overall['invoice_recall_pct']}% of them, and {overall['invoice_precision_pct']}% of flagged invoices were real injected anomalies. One vendor-master test found shared bank accounts, and {overall['governance_checks_failed']} of {overall['governance_checks_total']} data governance checks failed.

## Key findings
| Control | Injected | Flagged | Recall | Precision |
|---|---|---|---|---|
""" + "\n".join(
    f"| {r['control']} | {r['injected']} | {r['flagged']} | {r['recall_pct']}% | {r['precision_pct']}% |" for r in rows) + f"""

- **Duplicate payments:** {c['C1']['true_positives']} of {c['C1']['injected']} duplicate invoices found, worth {lakh(c['C1']['value_of_true_positives_inr'])} in invoices that could have been paid twice.
- **Split invoices:** recall is {c['C2']['recall_pct']}%. All missed split invoices are cases where no single pair of invoices exceeds the limit (mostly three-way splits), so a pairwise check cannot see them. A rolling vendor-level sum over the window would close this gap.
- **Approval and segregation controls:** rule-based tests caught {c['C3']['recall_pct']}% of segregation-of-duties breaches and {c['C5']['recall_pct']}% of approval-limit breaches.
- **Vendor master:** {c['C6']['true_positives']} vendor records share a bank account with another vendor, a common payment-fraud indicator.

## Data governance gaps
""" + "\n".join(f"- {g['check']}: {g['failing_records']} records" for g in gov) + f"""

## Recommendations
1. Block payment when vendor, amount and a date within 7 days match an existing invoice.
2. Add a rolling vendor-level spend check so that split invoices are caught as a group.
3. Enforce system-level separation between vendor creation and invoice approval.
4. Make approver and bank account mandatory fields, and block duplicate vendor names.
5. Re-run these tests monthly and review every exception with the process owner.

## Limitations
- The data is synthetic and the anomalies were injected by the author, so recall and precision describe this experiment, not real-world fraud rates.
- Rule thresholds (7 days, 3 days, 10%) were chosen by the author and were not tuned on separate data.
- A supplementary Isolation Forest model flagged {overall['isolation_forest_flagged']} invoices with recall {overall['isolation_forest_recall_pct']}% and precision {overall['isolation_forest_precision_pct']}%. It is weaker than the rule tests, so it is a secondary signal only.
"""
open(os.path.join(REPORTS, "findings_memo.md"), "w").write(memo)

print(metrics.to_string(index=False))
print(json.dumps(overall, indent=2))
print(gov_df.to_string(index=False))
