"""
bank_parsers.py - reads bank statements in several layouts and returns one standard form.

Supported:
  * CSV exports with different column names (Txn Date / Value Date / Date,
    Narration / Particulars / Description, Withdrawal / Debit, Deposit / Credit,
    or a single Amount column with a Dr/Cr column), several date formats,
    amounts with commas, 'Cr'/'Dr' suffixes or the rupee sign.
  * JSON in the shape of the Account Aggregator DEPOSIT data type (ReBIT FI
    schema: Account > Profile / Summary / Transactions > Transaction with type,
    mode, amount, currentBalance, transactionTimestamp, valueDate, txnId,
    narration, reference). Field names here follow the published schema as
    understood from ReBIT's documentation; check them against the current
    version at api.rebit.org.in before connecting to a real FIU integration.

Returns rows: {"date": "YYYY-MM-DD", "narration": str, "debit": float, "credit": float, "balance": float}
and classifies cheque / ECS / NACH returns as INWARD (borrower's own payment bounced)
or OUTWARD (a cheque the borrower deposited bounced).
"""
import csv
import json
import re
from datetime import datetime
from pathlib import Path

COLS = {
    "date": ["date", "txn date", "transaction date", "tran date", "value date", "posting date", "value dt"],
    "narration": ["narration", "particulars", "description", "remarks", "transaction details", "details"],
    "debit": ["debit", "withdrawal", "withdrawal amt", "withdrawal amount", "withdrawals", "dr", "debit amount"],
    "credit": ["credit", "deposit", "deposit amt", "deposit amount", "deposits", "cr", "credit amount"],
    "balance": ["balance", "closing balance", "balance amt", "running balance", "available balance"],
    "amount": ["amount", "txn amount", "transaction amount"],
    "drcr": ["dr cr", "dr/cr", "drcr", "type", "cr/dr", "debit/credit"],
}
DATE_FORMATS = ["%Y-%m-%d", "%d/%m/%Y", "%d/%m/%y", "%d-%m-%Y", "%d-%m-%y", "%d-%b-%Y", "%d-%b-%y",
                "%d %b %Y", "%d %b %y", "%d.%m.%Y"]

OUTWARD = [r"\bO/?W\b.*\b(RTN|RET|RETURN)", r"\bOW\s*CHQ\s*RTN", r"OUTWARD\s+RET", r"DEP(OSITED)?\s*CHQ\s*RET",
           r"CLG\s+RET.*DEPOSIT"]
INWARD = [r"\bI/?W\b.*\b(RTN|RET|RETURN)", r"\bIW\s*CHQ\s*RTN", r"INWARD\s+RET", r"\bCHQ\s+RET(URN)?\b.*INSUF",
          r"\b(ECS|NACH|ACH)\b.*\b(RTN|RETURN|BOUNCE|DISHON)", r"RETURN[-\s]*INSUFF", r"\bBOUNCE\b"]
EXCLUDE = [r"\bCHG|CHARGES?\b.*(ONLY)?$"]


def _key(h):
    return re.sub(r"[^a-z/ ]", "", h.lower().replace("_", " ")).replace(".", "").strip()


def _map_columns(header):
    mapping = {}
    for i, h in enumerate(header):
        k = _key(h)
        for std, names in COLS.items():
            if k in names and std not in mapping:
                mapping[std] = i
    return mapping


def parse_date(s):
    s = s.strip()[:20]
    if re.match(r"\d{4}-\d{2}-\d{2}T", s):
        return s[:10]
    for f in DATE_FORMATS:
        try:
            return datetime.strptime(s.strip(), f).strftime("%Y-%m-%d")
        except ValueError:
            pass
    raise ValueError(f"unrecognised date: {s}")


def parse_amount(s):
    s = (s or "").replace("₹", "").replace(",", "").strip()
    if not s or s in ("-", "--"):
        return 0.0, None
    m = re.match(r"^(-?[\d.]+)\s*(cr|dr)?\.?$", s, flags=re.I)
    if not m:
        raise ValueError(f"unrecognised amount: {s}")
    return float(m.group(1)), (m.group(2) or "").upper() or None


def classify(narration):
    n = narration.upper()
    if any(re.search(p, n) for p in OUTWARD):
        return "outward_return"
    if any(re.search(p, n) for p in INWARD):
        return "inward_return"
    return None


def parse_csv(path):
    with open(path, newline="", encoding="utf-8-sig") as f:
        raw = [r for r in csv.reader(f) if any(c.strip() for c in r)]
    # find the header row (some exports have account details above it)
    for hi, r in enumerate(raw[:15]):
        m = _map_columns(r)
        if "date" in m and "narration" in m and ("balance" in m):
            break
    else:
        raise ValueError("could not find the statement header row")
    rows, fmt = [], "debit/credit columns" if "debit" in m else "amount + Dr/Cr column"
    for r in raw[hi + 1:]:
        if len(r) <= max(m.values()):
            continue
        try:
            date = parse_date(r[m["date"]])
        except ValueError:
            continue                                     # footer / summary lines
        if "debit" in m and "credit" in m:
            debit, _ = parse_amount(r[m["debit"]])
            credit, _ = parse_amount(r[m["credit"]])
        else:
            amt, suffix = parse_amount(r[m["amount"]])
            side = (r[m["drcr"]].strip().upper() if "drcr" in m else suffix) or ""
            debit, credit = (amt, 0.0) if side.startswith("D") else (0.0, amt)
        bal, suffix = parse_amount(r[m["balance"]])
        if suffix == "DR":
            bal = -bal
        rows.append({"date": date, "narration": r[m["narration"]].strip(), "debit": debit, "credit": credit,
                     "balance": bal})
    return rows, fmt


def _get(d, *names):
    for n in names:
        if isinstance(d, dict):
            for k in d:
                if k.lower() == n.lower():
                    return d[k]
    return None


def parse_aa_json(path):
    data = json.loads(Path(path).read_text())
    acc = _get(data, "account") or data
    txns = _get(_get(acc, "transactions") or {}, "transaction") or []
    rows = []
    for t in txns:
        amt = float(_get(t, "amount"))
        typ = str(_get(t, "type")).upper()
        rows.append({"date": parse_date(str(_get(t, "valueDate") or _get(t, "transactionTimestamp"))),
                     "narration": str(_get(t, "narration") or ""),
                     "debit": amt if typ == "DEBIT" else 0.0, "credit": amt if typ == "CREDIT" else 0.0,
                     "balance": float(_get(t, "currentBalance"))})
    rows.sort(key=lambda r: r["date"])
    return rows, "Account Aggregator deposit JSON"


def load_statement(folder):
    folder = Path(folder)
    if (folder / "bank_statement.json").exists():
        return parse_aa_json(folder / "bank_statement.json")
    return parse_csv(folder / "bank_statement.csv")
