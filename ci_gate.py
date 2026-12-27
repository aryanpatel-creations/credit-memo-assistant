"""
ci_gate.py - the build FAILS if quality drops. Run after evaluate.py and evaluate_robustness.py.

A change that makes the system miss a planted fault, raise a false alarm, let a damaged
memo through, or mishandle a messy document cannot be merged.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).parent
THRESHOLDS = {"flag_recall": 1.0, "flag_precision": 1.0, "verifier_catch_rate": 1.0, "routing_accuracy": 1.0}


def check(m, rob):
    problems = [f"{k} = {m.get(k)} (needs >= {v})" for k, v in THRESHOLDS.items() if (m.get(k) or 0) < v]
    if (m.get("verifier_false_alarm_rate") or 0) > 0:
        problems.append(f"verifier false alarms = {m['verifier_false_alarm_rate']}")
    for k in ("control_tests_passed", "automation_tests_passed"):
        a, b = str(m.get(k, "0/1")).split("/")
        if a != b:
            problems.append(f"{k} = {m.get(k)}")
    if rob and (rob["route"] < rob["n"] or rob["flags"] < rob["n"] or rob["fields_ok"] < rob["fields"]):
        problems.append(f"robustness set: {rob}")
    return problems


def main():
    m = json.loads((ROOT / "output" / "evaluation_metrics.json").read_text())
    import evaluate_robustness
    rob = evaluate_robustness.main()
    problems = check(m, rob)
    if problems:
        print("QUALITY GATE FAILED:\n  " + "\n  ".join(problems))
        sys.exit(1)
    print("Quality gate passed.")


if __name__ == "__main__":
    main()
