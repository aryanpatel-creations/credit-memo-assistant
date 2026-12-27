"""
gateway.py - privacy and safety gateway in front of any external language model.

Before a request leaves the machine:
  1. only an ALLOW-LIST of facts is sent (ratios, sector, flags) - never documents,
     bank narrations, PAN, GSTIN, account numbers or promoter names
  2. the borrower's name is replaced by a token (BORROWER_1)
  3. free-text fields that came from the borrower (e.g. loan purpose) are checked for
     instruction-like text ("ignore previous instructions...") and neutralised
  4. the outgoing payload is scanned for identifier patterns; if any remain, the call is refused
After the reply comes back:
  5. tokens are put back locally; replies that leak identifiers or unknown tokens are refused
Every call is written to the audit log as a hash of what was sent, not the content.
"""
import hashlib
import json
import re

from security import mask

ALLOWED_KEYS = {
    "borrower_name", "constitution", "sector", "fy", "fy_prev", "facility_type", "purpose", "amount_txt",
    "tenor_months_txt", "vintage_years_txt", "revenue_txt", "revenue_growth_txt", "ebitda_margin_txt",
    "pat_margin_txt", "dscr_txt", "dscr_proj_avg_txt", "current_ratio_txt", "tol_tnw_txt",
    "interest_coverage_txt", "collateral_coverage_txt", "inward_bounces_txt", "gst_variance_pct_txt",
    "flag_codes", "decision_authority",
}
FREE_TEXT = {"purpose", "sector"}
INJECTION = re.compile(r"ignore (all|any|previous|prior|the above)|disregard|system prompt|you are now|"
                       r"act as|override|jailbreak|developer mode|\bapprove(d)?\b|\bsanction", re.I)


class GatewayRefused(Exception):
    pass


def sanitize_free_text(value, limit=120):
    v = re.sub(r"[\r\n\t]+", " ", str(value))[:limit]
    if INJECTION.search(v):
        return "[text removed by gateway: instruction-like content]", True
    return v, False


def prepare(facts):
    """Returns (payload, mapping, findings)."""
    findings = []
    payload = {k: v for k, v in facts.items() if k in ALLOWED_KEYS}
    dropped = sorted(set(facts) - ALLOWED_KEYS)
    if dropped:
        findings.append(f"dropped fields not on the allow-list: {dropped}")
    mapping = {}
    if payload.get("borrower_name"):
        mapping["BORROWER_1"] = payload["borrower_name"]
        payload["borrower_name"] = "BORROWER_1"
    for k in FREE_TEXT & set(payload):
        payload[k], hit = sanitize_free_text(payload[k])
        if hit:
            findings.append(f"instruction-like text removed from '{k}'")
    blob = json.dumps(payload, sort_keys=True)
    if mask(blob) != blob:
        raise GatewayRefused("identifier pattern found in outgoing payload; request not sent")
    return payload, mapping, findings


def restore(reply, mapping):
    blob = json.dumps(reply)
    if mask(blob) != blob:
        raise GatewayRefused("model reply contains identifier patterns; reply discarded")
    unknown = set(re.findall(r"\b[A-Z]+_\d+\b", blob)) - set(mapping)
    if unknown:
        raise GatewayRefused(f"model reply contains unknown tokens {sorted(unknown)}; reply discarded")
    out = {}
    for k, v in reply.items():
        for tok, real in mapping.items():
            v = v.replace(tok, real)
        out[k] = v
    return out


def payload_hash(payload):
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
