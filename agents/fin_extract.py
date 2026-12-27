"""
fin_extract.py - reads P&L and balance-sheet lines from statements in many layouts.

Real statements differ in label wording, column order, units (rupees, lakh,
crore), digit grouping (1,00,000 vs 100,000), note-number columns, brackets for
negatives, and some are scanned images. This module copes with all of these and
gives every field a CONFIDENCE score, so uncertain numbers go to a person
instead of silently into a credit memo.

  text layer present  -> pdfplumber text
  no text (scanned)   -> OCR with Tesseract (free, open source), confidence scaled
                         by Tesseract's own word confidence
  label matching      -> exact (1.00) > known synonym (0.95) > fuzzy match (ratio x 0.9)
  units               -> detected from the header; unclear units are flagged
"""
import difflib
import re
from pathlib import Path

import pdfplumber

FIELDS = {
    "revenue": ["revenue from operations", "revenue from operations net", "net revenue from operations",
                "net sales", "sales", "turnover", "total revenue from operations", "income from operations"],
    "opex": ["operating expenses excluding depreciation", "total operating expenses", "operating expenses",
             "total expenses excluding depreciation and finance costs", "operating costs"],
    "ebitda": ["ebitda", "operating profit ebitda", "operating profit", "earnings before interest tax depreciation and amortisation",
               "pbdit"],
    "depreciation": ["depreciation and amortisation", "depreciation and amortization expense",
                     "depreciation and amortisation expense", "depreciation", "depreciation amortization"],
    "interest": ["finance costs", "finance cost", "interest and finance charges", "interest expense",
                 "interest and bank charges", "finance charges"],
    "pbt": ["profit before tax", "profit loss before tax", "pbt", "profit before taxation"],
    "tax": ["tax expense", "total tax expense", "income tax expense", "provision for tax", "taxes"],
    "pat": ["profit after tax", "net profit after tax", "profit loss for the year", "pat", "net profit",
            "profit for the year"],
    "tnw": ["tangible net worth", "net worth", "total equity", "shareholders funds", "partners capital"],
    "term_debt": ["long term borrowings", "long-term borrowings", "term loans", "non current borrowings",
                  "secured term loans"],
    "wc_bank": ["short term bank borrowings working capital", "short term borrowings", "working capital borrowings",
                "cash credit and working capital loans", "current borrowings"],
    "ocl": ["other current liabilities", "trade payables and other current liabilities",
            "current liabilities other than bank borrowings"],
    "total_liabilities": ["total liabilities and net worth", "total equity and liabilities", "total liabilities",
                          "total funds employed and liabilities"],
    "fixed": ["net fixed assets", "property plant and equipment net", "property plant and equipment",
              "fixed assets net", "net block"],
    "inventory": ["inventories", "inventory", "stock in trade", "closing stock"],
    "receivables": ["trade receivables", "sundry debtors", "debtors", "accounts receivable"],
    "cash": ["cash and bank balances", "cash and cash equivalents", "cash bank balances", "cash and bank"],
    "oca": ["other current assets", "loans and advances and other current assets", "short term loans and advances"],
    "total_assets": ["total assets", "total application of funds"],
}
REQUIRED = ["revenue", "opex", "depreciation", "interest", "pbt", "tax", "pat", "tnw", "term_debt", "wc_bank",
            "ocl", "fixed", "inventory", "receivables", "cash", "oca"]
UNIT_TO_LAKH = {"lakh": 1.0, "crore": 100.0, "thousand": 0.01, "rupee": 1e-5, "million": 10.0}
NUM = r"\(?-?[\d,]+(?:\.\d+)?\)?|-"


def norm(label):
    s = label.lower().replace("&", " and ")
    s = re.sub(r"[^a-z ]+", " ", s)
    s = re.sub(r"\bnote\b|\bnotes\b|\bschedule\b", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def to_number(tok):
    tok = tok.strip()
    if tok in ("-", "--", "nil"):
        return 0.0
    neg = tok.startswith("(") and tok.endswith(")")
    v = float(tok.strip("()").replace(",", ""))
    return -v if neg else v


def detect_units(text):
    t = text.lower()
    patterns = [
        ("crore", r"(in|rs\.?|inr|amount)[^\n]{0,20}\bcrores?\b|\bcrores?\)"),
        ("lakh", r"(in|rs\.?|inr|amount)[^\n]{0,20}\b(lakhs?|lacs?)\b|\b(lakhs?|lacs?)\)"),
        ("million", r"(in|rs\.?|inr|amount)[^\n]{0,20}\bmillions?\b"),
        ("thousand", r"(in|rs\.?|inr|amount)[^\n]{0,20}\bthousands?\b|'000"),
        ("rupee", r"amount in (rs\.?|inr|rupees|₹)\s*\)?\s*$|\(in rupees\)|in actuals"),
    ]
    for unit, pat in patterns:
        if re.search(pat, t, flags=re.M):
            return unit, True
    return "lakh", False


FY_PAT = re.compile(r"(?:fy\s*)?(20\d\d)\s*[-/]\s*(\d\d)\b"
                    r"|(?:31(?:st)?[\s.\-/]*(?:march|mar|03)[\s.,\-/]*)(20\d\d|\d\d)\b"
                    r"|(?:march|mar)\s*31(?:st)?,?\s*(20\d\d)\b", re.I)


def detect_years(text):
    """Find the header with two financial years; returns them in column order as FY labels."""
    for line in text.splitlines():
        found = []
        for m in FY_PAT.finditer(line):
            if m.group(1):
                end = int(m.group(1)) + 1
            elif m.group(3):
                y = m.group(3)
                end = int(y) if len(y) == 4 else 2000 + int(y)
            else:
                end = int(m.group(4))
            found.append(end)
        if len(found) >= 2:
            return [f"FY{e - 1}-{str(e)[2:]}" for e in found[:2]], [found[0], found[1]]
    return None, None


def page_text(pdf_path, ocr_lang="eng"):
    """Returns (text, source, mean_confidence, line_confidence) where line_confidence maps
    each OCR line to the LOWEST word confidence on it (0-1). Text PDFs have confidence 1."""
    with pdfplumber.open(pdf_path) as pdf:
        text = "\n".join((p.extract_text() or "") for p in pdf.pages)
    if len(re.sub(r"\s", "", text)) >= 80:
        return text, "text", 1.0, {}
    # scanned: OCR every page, keep word-level confidence
    import pytesseract
    from pdf2image import convert_from_path
    lines, line_conf, confs = [], {}, []
    for img in convert_from_path(str(pdf_path), dpi=300):
        # Light denoise + Otsu threshold removes photocopy speckle before OCR
        try:
            import cv2
            import numpy as np
            gray = np.array(img.convert("L"))
            _, img_ocr = cv2.threshold(cv2.GaussianBlur(gray, (3, 3), 0), 0, 255,
                                       cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        except Exception:
            img_ocr = img
        d = pytesseract.image_to_data(img_ocr, lang=ocr_lang, config="--psm 6", output_type=pytesseract.Output.DICT)
        groups = {}
        for i, w in enumerate(d["text"]):
            if not w.strip() or float(d["conf"][i]) < 0:
                continue
            k = (d["block_num"][i], d["par_num"][i], d["line_num"][i])
            groups.setdefault(k, []).append((d["word_num"][i], w, float(d["conf"][i])))
        for k in sorted(groups):
            words = sorted(groups[k])
            line = " ".join(w for _, w, _ in words)
            lines.append(line)
            line_conf[line.strip()] = min(c for _, _, c in words) / 100
            confs += [c for _, _, c in words]
    mean_conf = (sum(confs) / len(confs) / 100) if confs else 0.0
    return "\n".join(lines), "ocr", mean_conf, line_conf


OCR_FIX = str.maketrans({":": ".", ";": ".", "l": "1", "I": "1", "O": "0", "o": "0", "S": "5"})


def repair_ocr_numbers(line):
    """Fix classic OCR confusions INSIDE number-like tokens only (1:07 -> 1.07, l2.5O -> 12.50).
    Returns (line, repaired?)."""
    out, changed = [], False
    for tok in line.split(" "):
        if re.fullmatch(r"\(?[\d,.:;lIOoS]+\)?", tok) and sum(ch.isdigit() for ch in tok) >= 2 \
                and re.search(r"[:;lIOoS]", tok):
            fixed = tok.translate(OCR_FIX)
            if re.fullmatch(NUM, fixed):
                out.append(fixed)
                changed = True
                continue
        out.append(tok)
    return " ".join(out), changed


def match_label(label):
    n = norm(label)
    if not n:
        return None, 0.0, ""
    best = (None, 0.0, "")
    for field, variants in FIELDS.items():
        if n == variants[0]:
            return field, 1.0, "exact"
        if n in variants:
            best = max(best, (field, 0.95, "synonym"), key=lambda b: b[1])
            continue
        for v in variants:
            r = difflib.SequenceMatcher(None, n, v).ratio()
            if r >= 0.86 and r * 0.9 > best[1]:
                best = (field, round(r * 0.9, 3), "fuzzy")
    return best


def extract(pdf_path):
    text, source, ocr_conf, line_conf = page_text(pdf_path)
    unit, unit_found = detect_units(text)
    factor = UNIT_TO_LAKH[unit]
    fy_labels, fy_ends = detect_years(text)
    if not fy_labels:
        raise ValueError(f"Could not find the two financial-year columns in {Path(pdf_path).name}")
    latest_first = fy_ends[0] > fy_ends[1]
    fy_latest, fy_prev = (fy_labels[0], fy_labels[1]) if latest_first else (fy_labels[1], fy_labels[0])
    found = {}
    for raw_line in text.splitlines():
        line = raw_line.replace("—", "-").replace("–", "-").strip()
        repaired = False
        if source == "ocr":
            line, repaired = repair_ocr_numbers(line)
        nums = re.findall(rf"(?:(?<=\s)|^)({NUM})(?=\s|$)", line)
        if len(nums) < 2:
            continue
        label = re.split(rf"\s(?:{NUM})(?=\s|$)", line, maxsplit=1)[0]
        label = re.sub(r"\s+\d{1,2}(\.\d)?$", "", label)          # trailing note number
        field, conf, method = match_label(label)
        if not field:
            continue
        try:
            a, b = to_number(nums[-2]), to_number(nums[-1])
        except ValueError:
            continue
        latest, prev = (a, b) if latest_first else (b, a)
        if source == "ocr":
            # a field is only as reliable as the least certain word on its line
            lc = line_conf.get(raw_line.strip(), ocr_conf)
            conf = round(conf * min(1.0, lc + 0.08), 3)
            if repaired:
                conf = round(min(conf, 0.85), 3)          # repaired digits must be checked by a person
                method = method + "+ocr-repaired"
        if field not in found or conf > found[field]["conf"]:
            found[field] = {"latest": latest * factor, "prev": prev * factor, "conf": conf, "method": method,
                            "label": label.strip()}
    if "ebitda" not in found and "revenue" in found and "opex" in found:
        found["ebitda"] = {"latest": found["revenue"]["latest"] - found["opex"]["latest"],
                           "prev": found["revenue"]["prev"] - found["opex"]["prev"],
                           "conf": min(found["revenue"]["conf"], found["opex"]["conf"]), "method": "derived",
                           "label": "(derived: revenue - operating expenses)"}
    for tot, parts in [("total_liabilities", ["tnw", "term_debt", "wc_bank", "ocl"]),
                       ("total_assets", ["fixed", "inventory", "receivables", "cash", "oca"])]:
        if tot not in found and all(p in found for p in parts):
            found[tot] = {k: sum(found[p][k] for p in parts) for k in ("latest", "prev")} | {
                "conf": min(found[p]["conf"] for p in parts), "method": "derived", "label": "(derived: sum of parts)"}
    missing = [f for f in REQUIRED if f not in found]
    if missing:
        raise ValueError(f"Could not read these lines from {Path(pdf_path).name}: {missing}")
    if not unit_found:
        for f in found.values():
            f["conf"] = round(min(f["conf"], 0.7), 3)
    step = (0.01 if unit == "crore" else 0.0) * 100 or 0.0      # rounding step in lakh for 2-dp crore figures
    return {
        "fy_prev": fy_prev, "fy_latest": fy_latest,
        "prev": {k: round(v["prev"], 4) for k, v in found.items()},
        "latest": {k: round(v["latest"], 4) for k, v in found.items()},
        "confidence": {k: v["conf"] for k, v in found.items()},
        "method": {k: v["method"] for k, v in found.items()},
        "labels": {k: v["label"] for k, v in found.items()},
        "units": unit, "units_detected": unit_found, "text_source": source,
        "ocr_confidence": round(ocr_conf, 3) if source == "ocr" else None,
        "rounding_step_lakh": step,
    }
