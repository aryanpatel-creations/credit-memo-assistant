"""
make_messy_applications.py - the ROBUSTNESS test set.

Takes golden-set companies and re-issues their documents the way real files
arrive: different label wording, latest year first, figures in rupees or crore,
Indian digit grouping, note-number columns, no EBITDA line, typos, no units,
a missing line, SCANNED (image-only) statements that need OCR, and bank
statements from three different layouts (two CSV styles and Account Aggregator JSON).

Writes data/robustness/APP-2xx and data/robustness_key.json.
Run make_synthetic_applications.py first.

  python make_messy_applications.py
  python run_pipeline.py --source data/robustness
  python evaluate_robustness.py
"""
import csv
import io
import json
import random
import shutil
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from make_synthetic_applications import LABELS

ROOT = Path(__file__).parent
SRC = ROOT / "data" / "applications"
OUT = ROOT / "data" / "robustness"

SYN = {"revenue": "Revenue from Operations (Net)", "opex": "Total operating expenses",
       "ebitda": "Operating profit (EBITDA)", "depreciation": "Depreciation & amortization expense",
       "interest": "Finance cost", "pbt": "Profit/(loss) before tax", "tax": "Total tax expense",
       "pat": "Net profit after tax", "tnw": "Net worth", "term_debt": "Long term borrowings",
       "wc_bank": "Short term borrowings", "ocl": "Trade payables and other current liabilities",
       "total_liabilities": "Total equity and liabilities", "fixed": "Property, plant and equipment (net)",
       "inventory": "Inventory", "receivables": "Sundry debtors", "cash": "Cash & cash equivalents",
       "oca": "Other current assets", "total_assets": "Total assets"}
TYPO = {"revenue": "Revenu from operatons", "interest": "Finance cots", "receivables": "Trade recievables",
        "depreciation": "Depreciaton and amortisation"}

VARIANTS = [
    dict(id="APP-201", base="APP-001", labels="syn", bank="bankA",
         what="Synonym labels; Bank A CSV layout with account details above the header"),
    dict(id="APP-202", base="APP-008", labels="std", latest_first=True, years="date", bank="bankB",
         what="Latest year first, dates as 31.03.YYYY; Bank B layout (single Amount + Dr/Cr column, Indian grouping)"),
    dict(id="APP-203", base="APP-003", labels="syn", unit="crore", bank="aa",
         what="Figures in INR crore (2 decimals); bank data as Account Aggregator JSON"),
    dict(id="APP-204", base="APP-001", labels="std", unit="rupee", indian=True, notes=True, drop=["ebitda"],
         bank="csv", what="Figures in rupees with Indian grouping, a note-number column, no EBITDA line"),
    dict(id="APP-205", base="APP-005", labels="syn", scanned=True, bank="bankA",
         what="SCANNED statement (needs OCR); 4 bounces written in Bank A style"),
    dict(id="APP-206", base="APP-006", labels="syn", scanned=True, latest_first=True, unit="crore", bank="aa",
         what="SCANNED, latest year first, INR crore; Account Aggregator JSON"),
    dict(id="APP-207", base="APP-001", labels="std", unit=None, bank="csv",
         what="Units not stated anywhere", extra_expected=["DQ_UNITS_UNCLEAR"]),
    dict(id="APP-208", base="APP-001", labels="std", drop=["pat"], bank="csv",
         what="Profit after tax line missing", expected_status="MANUAL_QUEUE"),
    dict(id="APP-209", base="APP-001", labels="typo", years="march", bank="csv",
         what="Typos in labels; 'March 31, YYYY' headers", extra_expected=["DQ_LOW_CONFIDENCE_EXTRACTION"]),
]


def indian(x):
    neg = x < 0
    s = f"{abs(x):.2f}"
    whole, dec = s.split(".")
    if len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        whole = ",".join(groups) + "," + tail
    out = f"{whole}.{dec}"
    return f"({out})" if neg else out


def fmt(v_lakh, unit, use_indian):
    v = {"crore": v_lakh / 100, "rupee": v_lakh * 1e5}.get(unit, v_lakh)
    return indian(v) if use_indian else f"{v:,.2f}"


def write_pdf(path, name, prev, latest, v):
    ss = getSampleStyleSheet()
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=15 * mm,
                            bottomMargin=15 * mm)
    unit = v.get("unit", "lakh")
    unit_txt = {"lakh": "(INR lakh)", "crore": "(Rs. in crore)", "rupee": "(Amount in Rs.)", None: ""}[unit]
    years = v.get("years", "fy")
    y_prev, y_late = {"fy": ("FY2024-25", "FY2025-26"), "date": ("31.03.2025", "31.03.2026"),
                      "march": ("March 31, 2025", "March 31, 2026")}[years]
    cols = [y_late, y_prev] if v.get("latest_first") else [y_prev, y_late]
    head = ["Particulars"] + (["Note"] if v.get("notes") else []) + cols
    data = [head]
    style = [("FONT", (0, 0), (-1, 0), "Helvetica-Bold"), ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
             ("FONTSIZE", (0, 0), (-1, -1), 10), ("LINEBELOW", (0, 0), (-1, 0), 0.5, colors.black)]
    labels = {"syn": SYN, "typo": {**{k: l for l, k in LABELS if k}, **TYPO}}.get(
        v.get("labels"), {k: l for l, k in LABELS if k})
    note_no = 20
    for label, key in LABELS:
        if key is None:
            title = label.split(" (")[0] + (f" {unit_txt}" if unit_txt else "")
            data.append([title] + ([""] if v.get("notes") else []) + ["", ""])
            style.append(("FONT", (0, len(data) - 1), (-1, len(data) - 1), "Helvetica-Bold"))
            continue
        if key in v.get("drop", []):
            continue
        a, b = fmt(prev[key], unit, v.get("indian")), fmt(latest[key], unit, v.get("indian"))
        vals = [b, a] if v.get("latest_first") else [a, b]
        note_no += 1
        data.append([labels[key]] + ([str(note_no)] if v.get("notes") else []) + vals)
    widths = [95 * mm] + ([15 * mm] if v.get("notes") else []) + [32 * mm, 32 * mm]
    t = Table(data, colWidths=widths)
    t.setStyle(TableStyle(style))
    story = [Paragraph(f"<b>{name}</b>", ss["Heading3"]),
             Paragraph("SYNTHETIC DATA - NOT A REAL COMPANY - audited financial statements (summary)", ss["Normal"]),
             Spacer(1, 6), t]
    doc.build(story)
    pdf_bytes = buf.getvalue()
    if v.get("scanned"):
        pdf_bytes = scan_like(pdf_bytes, seed=int(v["id"][-3:]))
    Path(path).write_bytes(pdf_bytes)


def scan_like(pdf_bytes, seed):
    """Turn a text PDF into an image-only PDF, slightly rotated and noisy, like a photocopy."""
    import cv2
    import numpy as np
    from pdf2image import convert_from_bytes
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas
    rng = np.random.default_rng(seed)
    img = np.array(convert_from_bytes(pdf_bytes, dpi=200)[0].convert("L"))
    h, w = img.shape
    m = cv2.getRotationMatrix2D((w / 2, h / 2), 0.6, 1.0)
    img = cv2.warpAffine(img, m, (w, h), borderValue=255)
    noise = rng.normal(0, 12, img.shape)
    img = np.clip(img.astype(float) + noise, 0, 255).astype("uint8")
    ok, png = cv2.imencode(".png", img)
    out = io.BytesIO()
    c = canvas.Canvas(out, pagesize=A4)
    c.drawImage(ImageReader(io.BytesIO(png.tobytes())), 0, 0, width=A4[0], height=A4[1])
    c.showPage()
    c.save()
    return out.getvalue()


def convert_bank(src_csv, dest_folder, style, rng):
    rows = list(csv.DictReader(open(src_csv)))
    dest_folder = Path(dest_folder)

    def narr(n):
        if n.startswith("IW CHQ RTN"):
            return {"bankA": f"I/W CHQ RTN INSUFF FUNDS {rng.randint(1000, 9999):06d}",
                    "bankB": "ECS RTN - BOUNCE INSUFFICIENT BAL",
                    "aa": "NACH RTN INSUFFICIENT FUNDS"}.get(style, n)
        if n.startswith("OW CHQ RTN"):
            return {"bankA": f"O/W RTN CHQ DEP {rng.randint(1000, 9999):06d} DRAWER INSUFF",
                    "bankB": f"CLG RET - DEPOSIT CHQ {rng.randint(1000, 9999)} RETURNED",
                    "aa": "OW CHQ RETURN DEPOSITED CHEQUE"}.get(style, n)
        return n

    if style == "csv":
        shutil.copy(src_csv, dest_folder / "bank_statement.csv")
        return
    if style == "bankA":
        with open(dest_folder / "bank_statement.csv", "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["Statement of account - SYNTHETIC"])
            w.writerow(["Account No", "XXXXXXXX1234"])
            w.writerow([])
            w.writerow(["Txn Date", "Value Date", "Narration", "Chq./Ref.No.", "Withdrawal Amt.", "Deposit Amt.",
                        "Closing Balance"])
            for r in rows:
                y, mth, d = r["date"].split("-")
                ds = f"{d}/{mth}/{y[2:]}"
                w.writerow([ds, ds, narr(r["narration"]), "", r["debit"], r["credit"], r["balance"]])
        return
    if style == "bankB":
        import datetime as dt
        with open(dest_folder / "bank_statement.csv", "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["Date", "Particulars", "Amount", "Dr/Cr", "Balance"])
            for r in rows:
                d = dt.date.fromisoformat(r["date"]).strftime("%d-%b-%Y")
                amt, side = (r["debit"], "DR") if r["debit"] else (r["credit"] or "0", "CR")
                w.writerow([d, narr(r["narration"]), indian(float(amt)), side, indian(float(r["balance"])) + " Cr"])
        return
    if style == "aa":
        txns = []
        for i, r in enumerate(rows):
            amt, typ = (float(r["debit"]), "DEBIT") if r["debit"] else (float(r["credit"] or 0), "CREDIT")
            txns.append({"txnId": f"T{i:05d}", "type": typ, "mode": "OTHERS", "amount": amt,
                         "currentBalance": float(r["balance"]), "transactionTimestamp": r["date"] + "T10:00:00+05:30",
                         "valueDate": r["date"], "narration": narr(r["narration"]), "reference": ""})
        doc = {"account": {"type": "deposit", "maskedAccNumber": "XXXXXXXX1234", "version": "2.0.0",
                           "linkedAccRef": "SYNTHETIC-REF",
                           "profile": {"holders": {"type": "SINGLE", "holder": [{"name": "SYNTHETIC"}]}},
                           "summary": {"type": "CURRENT", "currency": "INR"},
                           "transactions": {"startDate": rows[0]["date"], "endDate": rows[-1]["date"],
                                            "transaction": txns}}}
        (dest_folder / "bank_statement.json").write_text(json.dumps(doc, indent=1))


def main():
    key_src = json.loads((ROOT / "data" / "answer_key.json").read_text())["cases"]
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True)
    rng = random.Random(11)
    key = {"synthetic": True, "cases": {}}
    for v in VARIANTS:
        base = key_src[v["base"]]
        src = SRC / v["base"]
        dest = OUT / v["id"]
        dest.mkdir()
        app = json.loads((src / "application.json").read_text())
        app["app_id"] = v["id"]
        app["consent"]["consent_ref"] = f"CNS-{v['id']}"
        (dest / "application.json").write_text(json.dumps(app, indent=2))
        for f in ["gst_summary.csv", "kyc_declaration.txt"]:
            if (src / f).exists():
                shutil.copy(src / f, dest / f)
        convert_bank(src / "bank_statement.csv", dest, v["bank"], rng)
        # previous-year figures come from the base PDF itself so both years match the golden set
        from agents.fin_extract import extract
        e = extract(src / "financials.pdf")
        write_pdf(dest / "financials.pdf", app["borrower_name"], e["prev"], e["latest"], v)
        expected = v.get("expected_status", "READY_FOR_HUMAN_REVIEW")
        key["cases"][v["id"]] = {
            "base": v["base"], "what": v["what"], "expected_status": expected,
            "expected_flags": [] if expected == "MANUAL_QUEUE" else base["expected_flags"] + v.get("extra_expected", []),
            "truth_extracted_latest_fy": {k: x for k, x in e["latest"].items() if k not in v.get("drop", [])},
            "tolerance_lakh": {"crore": 0.51, "rupee": 0.001}.get(v.get("unit"), 0.006),
            "scanned": bool(v.get("scanned")),
        }
        print(f"  {v['id']}: {v['what']}")
    (ROOT / "data" / "robustness_key.json").write_text(json.dumps(key, indent=2))
    print(f"Wrote {len(VARIANTS)} robustness cases to {OUT}")


if __name__ == "__main__":
    main()
