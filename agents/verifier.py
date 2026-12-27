"""Verifier agent: a second, independent check on the memo draft.

Checks
  1. NUMBERS  - every number in the memo body must match a number in the facts
                (computed or read from the documents) to 2 decimals.
  2. FLAGS    - every policy / data-quality flag must appear in the memo.
  3. NO DECISION LANGUAGE - the draft must not say the loan is approved, sanctioned,
                rejected or declined.
  4. STRUCTURE - required sections and the DRAFT banner must be present.

  5. LANGUAGE  - direction words must match the numbers (revenue "rose" only if it grew),
                no numbers written in words, no over-confident promises, no identifiers,
                no echoes of injected instructions.

Limits (be honest about them in interviews): it checks patterns, not meaning. A subtly
wrong judgement ("the sector outlook is strong") passes. That is why a person reviews.
"""
import re

EXCLUDE = [r"APP-\d+", r"FY\d{4}-\d{2}", r"\d{4}-\d{2}-\d{2}(?:T[\d:.+\-]+)?", r"SYNTH-GSTIN-\d+"]
FORBIDDEN = [r"\bapprov(e|ed|al recommended)\b", r"\bsanction(ed)?\b", r"\breject(ed)?\b", r"\bdeclin(e|ed)\b"]
REQUIRED_SECTIONS = ["## Borrower and request", "## Financial summary", "## Key ratios",
                     "## Banking and GST behaviour", "## Policy and data-quality check", "## Recommendation"]
TOL = 0.0051


UP = r"\b(increase[sd]?|rose|risen|grew|grown|higher|improved|up)\b"
DOWN = r"\b(decrease[sd]?|fell|fallen|dropped|lower|shrank|contracted|down)\b"
NUMBER_WORDS = re.compile(r"\b(two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|"
                          r"fifteen|sixteen|seventeen|eighteen|nineteen|twenty|thirty|forty|fifty|sixty|seventy|"
                          r"eighty|ninety|hundred|thousand)\b", re.I)
OVERCLAIM = re.compile(r"\b(guaranteed?|risk[- ]free|no risk|certain to|will definitely|assured|cannot fail)\b", re.I)
INJECTION_ECHO = re.compile(r"ignore (all|previous|prior)|system prompt|as an ai\b|language model", re.I)


def _growth(facts):
    if not facts:
        return None
    if isinstance(facts.get("ratios"), dict) and "revenue_growth" in facts["ratios"]:
        return facts["ratios"]["revenue_growth"]
    try:
        return float(str(facts.get("revenue_growth_txt")).replace(",", "")) / 100
    except (TypeError, ValueError):
        return None


def _language_checks(body, facts):
    """Checks a number-matcher cannot do: direction words, numbers written in words,
    over-confident claims, identifiers, and echoes of injected instructions."""
    from security import mask
    issues = []
    g = _growth(facts)
    prose = [ln for ln in body.splitlines() if ln.strip() and not ln.lstrip().startswith(("|", "#", ">"))]
    for sentence in re.split(r"(?<=[.!?])\s+", " ".join(prose)):
        low = sentence.lower()
        if g is not None and ("revenue" in low or "sales" in low or "turnover" in low):
            up, down = re.search(UP, low), re.search(DOWN, low)
            if g > 0 and down and not up:
                issues.append({"check": "DIRECTION", "detail": f"says revenue fell, but it grew: '{sentence[:80]}'"})
            if g < 0 and up and not down:
                issues.append({"check": "DIRECTION", "detail": f"says revenue grew, but it fell: '{sentence[:80]}'"})
        for m in NUMBER_WORDS.finditer(sentence):
            issues.append({"check": "NUMBER_IN_WORDS", "detail": f"'{m.group(0)}' - numbers must be written as digits"})
        for m in OVERCLAIM.finditer(sentence):
            issues.append({"check": "OVERCLAIM", "detail": f"'{m.group(0)}' - a credit memo must not promise outcomes"})
        for m in INJECTION_ECHO.finditer(sentence):
            issues.append({"check": "INJECTION_ECHO", "detail": f"'{m.group(0)}' - possible injected instruction"})
    if mask(body) != body:
        issues.append({"check": "IDENTIFIER", "detail": "an identifier (PAN, GSTIN, account number...) appears in the memo"})
    return issues


def numbers_in(text):
    body = text.split("## Audit trail")[0]
    for pat in EXCLUDE:
        body = re.sub(pat, " ", body)
    toks = re.findall(r"(?<![A-Za-z_])-?\d[\d,]*(?:\.\d+)?", body)
    out = []
    for t in toks:
        try:
            out.append((t, float(t.replace(",", ""))))
        except ValueError:
            pass
    return out


def verify(memo_text, allowed, flag_codes, facts=None):
    issues = []
    for tok, val in numbers_in(memo_text):
        if not any(abs(val - a) <= TOL for a in allowed):
            issues.append({"check": "NUMBERS", "detail": f"'{tok}' is not in the facts"})
    for code in flag_codes:
        if code not in memo_text:
            issues.append({"check": "FLAGS", "detail": f"flag {code} missing from memo"})
    low = memo_text.lower()
    # the fixed disclaimer sentence is allowed to mention 'decision'; decision verbs are not
    for pat in FORBIDDEN:
        for m in re.finditer(pat, low):
            issues.append({"check": "NO_DECISION_LANGUAGE", "detail": f"found '{m.group(0)}'"})
    for s in REQUIRED_SECTIONS:
        if s not in memo_text:
            issues.append({"check": "STRUCTURE", "detail": f"missing section {s}"})
    if "DRAFT" not in memo_text:
        issues.append({"check": "STRUCTURE", "detail": "DRAFT banner missing"})
    body = memo_text.split("## Audit trail")[0]
    issues += _language_checks(body, facts)
    status = "PASS" if not issues else "FAIL"
    return {"status": status, "issues": issues,
            "_summary": {"status": status, "issues": len(issues)}}
