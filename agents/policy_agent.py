"""Policy agent: compares every metric with the (illustrative) policy rules.
It LISTS deviations. It never decides what to do about them."""
import operator

OPS = {">=": operator.ge, "<=": operator.le, ">": operator.gt, "<": operator.lt}


def evaluate(policy, metrics, dq_flags):
    flags, passed = [], []
    for rule in policy["rules"]:
        value = metrics.get(rule["metric"])
        if value is None:
            flags.append({"code": rule["code"] + "_NOT_COMPUTED", "severity": "HIGH", "metric": rule["metric"],
                          "observed": None, "threshold": rule["threshold"], "operator": rule["operator"],
                          "message": "Metric could not be computed - check manually.", "source": "system",
                          "type": "policy"})
            continue
        ok = OPS[rule["operator"]](round(value, 4), rule["threshold"])
        rec = {"code": rule["code"], "severity": rule["severity"], "metric": rule["metric"],
               "observed": round(value, 4), "threshold": rule["threshold"], "operator": rule["operator"],
               "message": rule.get("note", ""), "source": "policy.yaml", "type": "policy"}
        (passed if ok else flags).append(rec)
    flags = list(dq_flags) + flags
    n_high = sum(1 for f in flags if f["severity"] == "HIGH")
    authority = policy["human_authority"]["with_deviation" if flags else "no_deviation"]
    return {"flags": flags, "passed": passed, "decision_authority": authority,
            "_summary": {"flags": [f["code"] for f in flags], "high": n_high}}
