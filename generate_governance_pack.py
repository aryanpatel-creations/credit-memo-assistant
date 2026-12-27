"""
generate_governance_pack.py - builds the evidence a validator, auditor or interviewer asks for.

  python generate_governance_pack.py

Writes:
  docs/ai_inventory.md         one entry per agent (RBI RAAI guidance paras 106-107 fields)
  docs/validation_evidence.md  test results, golden set, robustness set, public benchmark,
                               load test and recovery drill, collected from this machine's runs
Run the evaluations first (see README); missing reports are listed as "not run".
"""
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import yaml

ROOT = Path(__file__).parent
OUT = ROOT / "output"
DOCS = ROOT / "docs"


def inventory():
    from store import versions
    reg = yaml.safe_load((ROOT / "config" / "agents_registry.yaml").read_text())
    L = ["# AI inventory", "", f"Generated {datetime.now(timezone.utc):%Y-%m-%d} from config/agents_registry.yaml. "
         f"Code version {versions.CODE_VERSION}, policy {versions.policy_version(ROOT)}.", "",
         "| Agent | Purpose and scope | Accountable owner | Risk tier | Underlying model | Autonomy and human involvement | "
         "Allowed actions | Testing |", "|---|---|---|---|---|---|---|---|"]
    tests = {"intake_agent": "test_inputs, test_controls", "spreading_agent": "test_inputs, evaluate",
             "banking_agent": "test_inputs, robustness", "policy_agent": "evaluate (flag precision/recall)",
             "risk_agent": "evaluate", "memo_agent": "test_redteam, verifier mutation test",
             "verifier_agent": "mutation test, test_redteam", "monitor_agent": "test_ops, monitor alerts"}
    for name, a in reg["agents"].items():
        model = {"none": "Deterministic code", "llm": "Template (default) or Gemini via privacy gateway"}.get(a["model"], a["model"])
        L.append(f"| {name} | {a['purpose']} | {a['owner']} | {a['risk_tier']} | {model} | "
                 f"Prepares; a person reviews every file; cannot decide | {', '.join(a['allowed_actions'])} | {tests.get(name, '')} |")
    L += ["", f"Human-only actions (no agent may hold them): {', '.join(reg['human_only_actions'])}.",
          "Material changes and incidents: see the audit log (policy_approved, kill_switch_changed, incident_logged events)."]
    (DOCS / "ai_inventory.md").write_text("\n".join(L) + "\n")


def section(title, path):
    p = OUT / path
    if not p.exists():
        return [f"## {title}", "", f"_Not run on this machine yet ({path})._", ""]
    body = p.read_text().split("\n", 1)[1] if p.read_text().startswith("#") else p.read_text()
    return [f"## {title}", body.replace("\n## ", "\n### "), ""]


def evidence():
    r = subprocess.run([sys.executable, "-m", "pytest", "-q", "tests/"], cwd=ROOT, capture_output=True, text=True)
    summary = [ln for ln in r.stdout.strip().splitlines() if "passed" in ln or "failed" in ln][-1:] or ["(no result)"]
    files = sorted(p.name for p in (ROOT / "tests").glob("test_*.py"))
    L = ["# Validation evidence pack", "",
         f"Generated {datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC on this machine. Synthetic data only.", "",
         "## Automated tests", "", f"`python -m pytest -q tests/` -> **{summary[0]}**", "",
         "Test files: " + ", ".join(files), ""]
    L += section("Golden set (planted faults)", "evaluation_report.md")
    L += section("Robustness set (messy layouts, units, scans, bank formats)", "robustness_report.md")
    L += section("Public benchmark (rating rationales)", "public_benchmark_report.md")
    L += section("Load test", "load_test_report.md")
    L += section("Backup and recovery drill", "dr_drill_report.md")
    (DOCS / "validation_evidence.md").write_text("\n".join(L) + "\n")
    return summary[0]


if __name__ == "__main__":
    DOCS.mkdir(exist_ok=True)
    inventory()
    print("Tests:", evidence())
    print("Wrote docs/ai_inventory.md and docs/validation_evidence.md")
