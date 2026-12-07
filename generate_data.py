"""Generate a SYNTHETIC procure-to-pay dataset with injected control anomalies.

Everything is seeded, so the same data is produced on every run.
The file data/injected_anomalies.csv is the ground truth used to score the control tests.
All names, accounts and amounts are fictional. No real company data is used.
"""
import csv
import os
import random
from datetime import date, timedelta

SEED = 42
APPROVAL_LIMIT = 50000          # invoices above this need a senior approver
N_BASE_INVOICES = 7000
random.seed(SEED)

HERE = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(HERE, "..", "data")
os.makedirs(DATA_DIR, exist_ok=True)

START, END = date(2025, 1, 1), date(2025, 12, 31)


def rand_date():
    return START + timedelta(days=random.randint(0, (END - START).days))


USERS = [
    ("U01", "vendor_admin"), ("U02", "vendor_admin"), ("U03", "vendor_admin"), ("U04", "vendor_admin"),
    ("U05", "junior_approver"), ("U06", "junior_approver"), ("U07", "junior_approver"),
    ("U08", "senior_approver"), ("U09", "senior_approver"),
    ("U10", "ap_clerk"), ("U11", "ap_clerk"), ("U12", "ap_clerk"),
]
ADMINS = [u for u, r in USERS if r == "vendor_admin"]
JUNIORS = [u for u, r in USERS if r == "junior_approver"]
SENIORS = [u for u, r in USERS if r == "senior_approver"]
CLERKS = [u for u, r in USERS if r == "ap_clerk"]

PREFIX = ["Apex", "Bluewave", "Cedar", "Delta", "Evergreen", "Falcon", "Granite", "Horizon", "Indus", "Juniper",
          "Keystone", "Lotus", "Metro", "Nimbus", "Orbit", "Pioneer", "Quartz", "Redwood", "Summit", "Titan"]
SUFFIX = ["Supplies", "Logistics", "Services", "Traders", "Solutions", "Industries", "Systems", "Enterprises"]


def bank():
    return "AC" + "".join(random.choice("0123456789") for _ in range(10))


# ---------- vendors ----------
names = [f"{p} {s}" for p in PREFIX for s in SUFFIX]
random.shuffle(names)
vendors = []
for i, nm in enumerate(names[:150], start=1):
    vendors.append({
        "vendor_id": f"V{i:04d}", "vendor_name": nm, "bank_account": bank(),
        "created_by": random.choice(ADMINS), "created_date": rand_date().isoformat(),
        "round_amounts": random.random() < 0.10,      # some vendors bill in round numbers
    })
vendor_by_id = {v["vendor_id"]: v for v in vendors}

invoices = []      # list of dicts
labels = []        # (anomaly_type, record_type, record_id)
seq = {"n": 0}


def add_invoice(v, amount, inv_date, approved_by=None, po_id=None, po_amount=None, invoice_no=None):
    seq["n"] += 1
    n = seq["n"]
    amount = round(amount, 2)
    if po_amount is None:
        po_amount = round(amount / random.uniform(0.92, 1.04), 2)
    if approved_by is None:
        approved_by = random.choice(SENIORS) if amount > APPROVAL_LIMIT else random.choice(JUNIORS + SENIORS)
    row = {
        "invoice_id": n,
        "invoice_no": invoice_no or f"INV-{v['vendor_id'][1:]}-{n:05d}",
        "vendor_id": v["vendor_id"],
        "po_id": po_id or f"PO{n:05d}",
        "po_amount": po_amount,
        "amount": amount,
        "invoice_date": inv_date.isoformat(),
        "created_by": random.choice(CLERKS),
        "approved_by": approved_by,
        "payment_date": (inv_date + timedelta(days=random.randint(10, 45))).isoformat(),
    }
    invoices.append(row)
    return row


# ---------- normal invoices ----------
for _ in range(N_BASE_INVOICES):
    v = random.choice(vendors)
    if random.random() < 0.05:
        amt = random.uniform(55000, 250000)
    else:
        amt = min(max(random.lognormvariate(9.4, 0.8), 500), 45000)
        if v["round_amounts"]:
            amt = max(round(amt / 500) * 500, 500)
    add_invoice(v, amt, rand_date())

base_ids = [r["invoice_id"] for r in invoices]
small_ids = [r["invoice_id"] for r in invoices if r["amount"] <= 40000]
large_ids = [r["invoice_id"] for r in invoices if r["amount"] > APPROVAL_LIMIT]
by_id = {r["invoice_id"]: r for r in invoices}
used = set()


def pick(pool, k):
    cand = [x for x in pool if x not in used]
    chosen = random.sample(cand, k)
    used.update(chosen)
    return chosen


# ---------- inject: SoD (vendor creator approves the invoice) ----------
for iid in pick(small_ids, 40):
    r = by_id[iid]
    r["approved_by"] = vendor_by_id[r["vendor_id"]]["created_by"]
    labels.append(("segregation_of_duties", "invoice", iid))

# ---------- inject: PO over-billing (invoice > 110% of PO) ----------
for iid in pick([i for i in small_ids if by_id[i]["po_amount"] * 1.5 < APPROVAL_LIMIT], 50):
    r = by_id[iid]
    r["amount"] = round(r["po_amount"] * random.uniform(1.15, 1.5), 2)
    labels.append(("po_overbilling", "invoice", iid))

# ---------- inject: approval limit breach (large invoice approved by junior) ----------
for iid in pick(large_ids, 30):
    by_id[iid]["approved_by"] = random.choice(JUNIORS)
    labels.append(("approval_limit_breach", "invoice", iid))

# ---------- inject: duplicate invoices (copy of an earlier invoice, 1-7 days later) ----------
for iid in pick([i for i in small_ids if i not in {x[2] for x in labels}], 60):
    o = by_id[iid]
    v = vendor_by_id[o["vendor_id"]]
    d = date.fromisoformat(o["invoice_date"]) + timedelta(days=random.randint(1, 7))
    same_no = random.random() < 0.5
    new = add_invoice(v, o["amount"], d, po_id=o["po_id"], po_amount=o["po_amount"],
                      invoice_no=o["invoice_no"] if same_no else o["invoice_no"] + "A")
    labels.append(("duplicate_invoice", "invoice", new["invoice_id"]))

# ---------- inject: split invoices (one purchase split to stay under the approval limit) ----------
for _ in range(25):
    v = random.choice(vendors)
    base = rand_date() - timedelta(days=3)
    total = APPROVAL_LIMIT * random.uniform(1.2, 1.8)
    parts_n = 2 if random.random() < 0.6 else 3
    if parts_n == 2:
        a = total * random.uniform(0.45, 0.55)
        parts = [a, total - a]
    else:
        a, b = total * random.uniform(0.28, 0.38), total * random.uniform(0.28, 0.38)
        parts = [a, b, total - a - b]
    if any(p >= APPROVAL_LIMIT * 0.97 or p < 0.3 * APPROVAL_LIMIT for p in parts):
        parts = [total / parts_n] * parts_n
    for p in parts:
        r = add_invoice(v, p, base + timedelta(days=random.randint(0, 2)), approved_by=random.choice(JUNIORS))
        labels.append(("split_invoice", "invoice", r["invoice_id"]))

# ---------- inject: vendors sharing a bank account ----------
shared = random.sample(vendors, 16)
for a, b in zip(shared[:8], shared[8:]):
    b["bank_account"] = a["bank_account"]
    labels.append(("shared_bank_account", "vendor", a["vendor_id"]))
    labels.append(("shared_bank_account", "vendor", b["vendor_id"]))

# ---------- data quality / governance defects (counted separately, not scored) ----------
labelled_inv = {x[2] for x in labels if x[1] == "invoice"}
clean_ids = [i for i in base_ids if i not in labelled_inv]
for iid in random.sample(clean_ids, 12):
    by_id[iid]["approved_by"] = ""                    # missing approver
for iid in random.sample([i for i in clean_ids if by_id[i]["approved_by"] != ""], 8):
    r = by_id[iid]                                    # payment dated before the invoice
    r["payment_date"] = (date.fromisoformat(r["invoice_date"]) - timedelta(days=random.randint(1, 5))).isoformat()
shared_ids = {x[2] for x in labels if x[1] == "vendor"}
for v in random.sample([v for v in vendors if v["vendor_id"] not in shared_ids], 5):
    v["bank_account"] = ""                            # missing bank account
for v in random.sample([v for v in vendors if v["vendor_id"] not in shared_ids], 6):
    vendors.append({                                  # duplicate vendor record, name typed differently
        "vendor_id": f"V{len(vendors) + 1:04d}", "vendor_name": v["vendor_name"].upper() + " ",
        "bank_account": bank(), "created_by": random.choice(ADMINS),
        "created_date": rand_date().isoformat(), "round_amounts": False,
    })


def write(path, rows, cols):
    with open(os.path.join(DATA_DIR, path), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(cols)
        for r in rows:
            w.writerow([r[c] for c in cols] if isinstance(r, dict) else r)


write("users.csv", USERS, ["user_id", "role"])
write("vendors.csv", vendors, ["vendor_id", "vendor_name", "bank_account", "created_by", "created_date"])
write("invoices.csv", invoices, ["invoice_id", "invoice_no", "vendor_id", "po_id", "po_amount", "amount",
                                 "invoice_date", "created_by", "approved_by", "payment_date"])
write("injected_anomalies.csv", labels, ["anomaly_type", "record_type", "record_id"])
print(f"vendors={len(vendors)} invoices={len(invoices)} injected_labels={len(labels)}")
