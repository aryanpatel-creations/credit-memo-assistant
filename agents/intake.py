"""Intake agent: is the file complete, and what do the documents say?

Deterministic code, no LLM. Statements are read by agents/fin_extract.py (many
layouts, OCR for scans, a confidence score per figure); bank statements by
agents/bank_parsers.py (several CSV layouts or Account Aggregator JSON).
"""
import csv
import json
from pathlib import Path


def check_documents(folder, required):
    """A requirement written as 'a.csv|a.json' is met by either file."""
    folder = Path(folder)
    present = {p.name for p in folder.iterdir()}
    missing = [d for d in required if not any(alt in present for alt in d.split("|"))]
    return {"present": sorted(present), "missing": missing,
            "_summary": {"missing": missing, "complete": not missing}}


LOW_CONFIDENCE = 0.90


def extract_financials(pdf_path):
    """Layout-tolerant extraction (agents/fin_extract.py) plus data-quality flags for
    anything a person should check before relying on it."""
    from agents import fin_extract
    r = fin_extract.extract(pdf_path)
    dq = []
    low = sorted(k for k, c in r["confidence"].items() if c < LOW_CONFIDENCE)
    if low:
        dq.append({"code": "DQ_LOW_CONFIDENCE_EXTRACTION", "severity": "MEDIUM", "metric": "extraction",
                   "observed": ", ".join(low), "threshold": "high confidence", "operator": ">=",
                   "message": "Check these figures against the source document before relying on them.",
                   "source": Path(pdf_path).name, "type": "data_quality"})
    if not r["units_detected"]:
        dq.append({"code": "DQ_UNITS_UNCLEAR", "severity": "HIGH", "metric": "units",
                   "observed": "not stated", "threshold": "stated in header", "operator": "==",
                   "message": "Units not found in the statement header; figures were read as INR lakh.",
                   "source": Path(pdf_path).name, "type": "data_quality"})
    r["dq_flags"] = dq
    r["_summary"] = {"fields": len(r["latest"]), "source": r["text_source"], "units": r["units"],
                     "low_confidence": low}
    return r


def load_file(folder):
    from agents.bank_parsers import load_statement
    folder = Path(folder)
    app = json.loads((folder / "application.json").read_text())
    bank, bank_format = load_statement(folder)
    with open(folder / "gst_summary.csv") as f:
        gst = list(csv.DictReader(f))
    return {"application": app, "bank_rows": bank, "bank_format": bank_format, "gst_rows": gst,
            "_summary": {"bank_rows": len(bank), "bank_format": bank_format, "gst_months": len(gst)}}
