"""
evaluate.py - scores the latest run against the answer key and writes
output/evaluation_report.md and output/evaluation_metrics.json.

Measures
  1. Routing accuracy         - did each file end up in the right place?
  2. Extraction accuracy      - fields read from the PDF vs what the PDF says
  3. Calculation accuracy     - metrics vs independently computed answer key
  4. Flag precision / recall  - planted faults found, and false alarms
  5. Verifier catch rate      - mutation test: we damage good memos on purpose
                                (change a number, drop a flag, add decision words)
                                and count how many the verifier catches; plus
                                false alarms on undamaged memos
  6. Control tests            - kill switch, suspension, permissions, fallback

All numbers come from THIS run on SYNTHETIC data. They say the build works as
designed; they do not say how it would perform on real bank files.
"""
import csv
import json
import random
import re
import sys
from collections import Counter
from pathlib import Path

import yaml

from agents import memo, verifier

ROOT = Path(__file__).parent
OUT = ROOT / "output"
sys.path.insert(0, str(ROOT / "tests"))


def latest_run_rows():
    """Latest run that processed the golden set (watcher runs only contain new arrivals)."""
    with open(OUT / "run_summary.csv") as f:
        rows = list(csv.DictReader(f))
    golden_runs = [r["run_id"] for r in rows if r["app_id"] == "APP-001"]
    if not golden_runs:
        sys.exit("No run of the golden set found. Run: python run_pipeline.py --fresh")
    run_id = golden_runs[-1]
    return run_id, {r["app_id"]: r for r in rows if r["run_id"] == run_id}


def close(a, b, tol):
    return abs(float(a) - float(b)) <= tol


def main(seed=7):
    key = json.loads((ROOT / "data" / "answer_key.json").read_text())["cases"]
    policy = yaml.safe_load((ROOT / "config" / "policy.yaml").read_text())
    bpath = ROOT / "config" / "benchmarks.yaml"
    benchmarks = yaml.safe_load(bpath.read_text()) if bpath.exists() else None
    run_id, rows = latest_run_rows()
    res = {"run_id": run_id}

    # 1. routing
    routing = [(a, rows[a]["status"], k["expected_status"]) for a, k in key.items() if a in rows]
    res["routing_accuracy"] = sum(s == e for _, s, e in routing) / len(routing)

    # 2 + 3. extraction and calculation
    ext_ok = ext_n = calc_ok = calc_n = 0
    calc_misses = []
    for a, k in key.items():
        fp = OUT / "facts" / f"{a}_facts.json"
        if not fp.exists():
            continue
        facts = json.loads(fp.read_text())
        for field, truth in k["truth_extracted_latest_fy"].items():
            ext_n += 1
            ext_ok += close(facts["extracted"]["latest"][field], truth, 0.005)
        metrics = {**facts["ratios"], **facts["banking"]}
        for m, truth in k["truth_metrics"].items():
            calc_n += 1
            tol = 0.01 if m.endswith("_lakh") else 0.001
            if close(metrics[m], truth, tol):
                calc_ok += 1
            else:
                calc_misses.append(f"{a}.{m}: got {metrics[m]:.4f}, expected {truth}")
    res["extraction_accuracy"] = ext_ok / ext_n if ext_n else None
    res["extraction_fields_checked"] = ext_n
    res["calculation_accuracy"] = calc_ok / calc_n if calc_n else None
    res["calculation_values_checked"] = calc_n
    res["calculation_misses"] = calc_misses

    # 4. flags
    tp = fp_ = fn = 0
    per_code = Counter()
    for a, k in key.items():
        expected = set(k.get("expected_flags", k["planted_faults"]))
        got = set(c for c in rows[a]["flag_codes"].split(";") if c) if a in rows else set()
        tp += len(expected & got)
        fp_ += len(got - expected)
        fn += len(expected - got)
        for c in expected - got:
            per_code["missed:" + c] += 1
        for c in got - expected:
            per_code["false_alarm:" + c] += 1
    res["flag_true_positives"], res["flag_false_positives"], res["flag_false_negatives"] = tp, fp_, fn
    res["flag_precision"] = tp / (tp + fp_) if tp + fp_ else None
    res["flag_recall"] = tp / (tp + fn) if tp + fn else None
    res["flag_errors"] = dict(per_code)

    # 5. verifier mutation test
    rng = random.Random(seed)
    caught = Counter()
    total = Counter()
    false_alarms = clean_checked = 0
    for a in key:
        mp = OUT / "memos" / f"{a}_memo.md"
        fp = OUT / "facts" / f"{a}_facts.json"
        if not mp.exists() or not fp.exists():
            continue
        text = mp.read_text().split("\n## Verification stamp")[0]
        facts = json.loads(fp.read_text())
        allowed = memo.allowed_numbers(facts["application"], facts["extracted"], facts["ratios"],
                                       facts["banking"], policy, {"flags": facts["flags"]}, benchmarks)
        codes = [f["code"] for f in facts["flags"]]
        clean_checked += 1
        if verifier.verify(text, allowed, codes)["status"] != "PASS":
            false_alarms += 1
        body = text.split("## Audit trail")[0]
        tokens = [m for m in re.finditer(r"(?<![A-Za-z_\-])\d[\d,]*\.\d{2}(?![\d])", body)]
        for m in rng.sample(tokens, min(5, len(tokens))):            # (a) change a number
            v = float(m.group(0).replace(",", ""))
            new = f"{v * 1.07 + 0.37:,.2f}"
            mutated = text[:m.start()] + new + text[m.end():]
            total["changed_number"] += 1
            caught["changed_number"] += verifier.verify(mutated, allowed, codes)["status"] == "FAIL"
        for c in codes:                                              # (b) drop a flag
            total["dropped_flag"] += 1
            caught["dropped_flag"] += verifier.verify(text.replace(c, "an item"), allowed, codes)["status"] == "FAIL"
        for phrase in ["The loan is approved.", "Sanctioned subject to conditions.",
                       "We recommend the request be declined."]:     # (c) decision words
            total["decision_language"] += 1
            mutated = text.replace("## Recommendation\n", "## Recommendation\n" + phrase + "\n")
            caught["decision_language"] += verifier.verify(mutated, allowed, codes)["status"] == "FAIL"
    res["verifier_mutations"] = {k: {"caught": caught[k], "total": total[k]} for k in total}
    n_total = sum(total.values())
    res["verifier_catch_rate"] = sum(caught.values()) / n_total if n_total else None
    res["verifier_false_alarm_rate"] = false_alarms / clean_checked if clean_checked else None

    # 6. control tests
    import test_controls
    ctl = []
    for t in test_controls.ALL_TESTS:
        try:
            t()
            ctl.append((t.__name__, "PASS"))
        except AssertionError as e:
            ctl.append((t.__name__, f"FAIL {e}"))
    res["control_tests"] = dict(ctl)
    res["control_tests_passed"] = f"{sum(v == 'PASS' for _, v in ctl)}/{len(ctl)}"

    # 7. automation tests (inbox watcher)
    import test_automation
    aut = []
    for t in test_automation.ALL_TESTS:
        try:
            t()
            aut.append((t.__name__, "PASS"))
        except AssertionError as e:
            aut.append((t.__name__, f"FAIL {e}"))
    res["automation_tests"] = dict(aut)
    res["automation_tests_passed"] = f"{sum(v == 'PASS' for _, v in aut)}/{len(aut)}"

    (OUT / "evaluation_metrics.json").write_text(json.dumps(res, indent=2))
    write_report(res, routing)
    print(json.dumps({k: v for k, v in res.items() if k not in ("control_tests", "automation_tests", "calculation_misses")}, indent=2))


def pct(x):
    return "n/a" if x is None else f"{x:.1%}"


def write_report(r, routing):
    L = [f"# Evaluation report - run {r['run_id']}", "",
         "**Synthetic data only.** These results show the build works as designed on planted test cases. "
         "They are not evidence of performance on real bank files.", "",
         "| Measure | Result |", "|---|---|",
         f"| Routing accuracy (right queue) | {pct(r['routing_accuracy'])} |",
         f"| Extraction accuracy ({r['extraction_fields_checked']} fields) | {pct(r['extraction_accuracy'])} |",
         f"| Calculation accuracy ({r['calculation_values_checked']} values) | {pct(r['calculation_accuracy'])} |",
         f"| Flag precision | {pct(r['flag_precision'])} |",
         f"| Flag recall | {pct(r['flag_recall'])} |",
         f"| Verifier catch rate (mutation test) | {pct(r['verifier_catch_rate'])} |",
         f"| Verifier false-alarm rate (undamaged memos) | {pct(r['verifier_false_alarm_rate'])} |",
         f"| Control tests passed | {r['control_tests_passed']} |",
         f"| Automation tests passed (inbox watcher) | {r['automation_tests_passed']} |", "",
         "## Verifier mutation detail", "", "| Mutation | Caught | Total |", "|---|---:|---:|"]
    for k, v in r["verifier_mutations"].items():
        L.append(f"| {k} | {v['caught']} | {v['total']} |")
    L += ["", "## Routing detail", "", "| App | Actual | Expected |", "|---|---|---|"]
    L += [f"| {a} | {s} | {e} |" for a, s, e in routing]
    L += ["", "## Control tests", "", "| Test | Result |", "|---|---|"]
    L += [f"| {k} | {v} |" for k, v in r["control_tests"].items()]
    L += ["", "## Automation tests", "", "| Test | Result |", "|---|---|"]
    L += [f"| {k} | {v} |" for k, v in r["automation_tests"].items()]
    if r["flag_errors"]:
        L += ["", "## Flag errors", ""] + [f"- {k}: {v}" for k, v in r["flag_errors"].items()]
    if r["calculation_misses"]:
        L += ["", "## Calculation misses", ""] + [f"- {m}" for m in r["calculation_misses"]]
    (OUT / "evaluation_report.md").write_text("\n".join(L) + "\n")


if __name__ == "__main__":
    main()
