"""
versions.py - every memo records exactly which code, policy, prompt and model made it.

If a memo is questioned a year later, these stamps tell you what produced it,
which is what model-risk reviewers and auditors ask first.
"""
import hashlib
from pathlib import Path

import yaml

CODE_VERSION = "3.0.0"


def _short(text):
    return hashlib.sha256(text.encode()).hexdigest()[:10]


def policy_version(root):
    raw = (Path(root) / "config" / "policy.yaml").read_text()
    v = (yaml.safe_load(raw) or {}).get("version", "unversioned")
    return f"{v}+{_short(raw)}"


def prompt_version():
    import llm
    return f"p-{_short(llm.SYSTEM_PROMPT + llm.TEMPLATE_VERSION)}"


def stamp(root, model):
    return {"code_version": CODE_VERSION, "policy_version": policy_version(root),
            "prompt_version": prompt_version(), "model": model}
