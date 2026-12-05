"""
run_eval.py — Ground-truth evaluation runner comparing qualification rules
against evals/datasets/*.jsonl and computing precision, recall, evidence accuracy,
and stage-loss metrics.
"""
from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import agent  # noqa: E402


def load_dataset(path: Path) -> list[dict[str, Any]]:
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            rows.append(json.loads(line))
    return rows


def evaluate_dataset(dataset_path: Path) -> dict[str, Any]:
    rows = load_dataset(dataset_path)
    tp = fp = fn = tn = 0
    exp_tp = exp_fp = exp_fn = 0
    si_tp = si_fp = si_fn = 0
    ev_valid = 0
    sol_fit_ok = 0
    strat_recall: Counter = Counter()
    needs_review_count = sum(1 for r in rows if r.get("needs_human_review"))

    for r in rows:
        post = r["post"]
        v = dict(r["model_verdict"])
        v["score"], dims = agent.compute_weighted_prospect_score(v, post.get("created", 0))
        v.update(dims)

        outcome, _ = agent.passes_qualification_gates(v, post)
        pred_qual = outcome == "qualified"
        gold_qual = r["gold_label"] in ("explicit", "strong_inferred")

        if pred_qual and gold_qual:
            tp += 1
            strat_recall[r.get("retrieval_strategy", "unknown")] += 1
        elif pred_qual and not gold_qual:
            fp += 1
        elif not pred_qual and gold_qual:
            fn += 1
        else:
            tn += 1

        pred_ic = v.get("intent_classification") if pred_qual else "unqualified"
        gold_ic = r["gold_label"]
        if pred_ic == "explicit" and gold_ic == "explicit":
            exp_tp += 1
        elif pred_ic == "explicit" and gold_ic != "explicit":
            exp_fp += 1
        elif pred_ic != "explicit" and gold_ic == "explicit":
            exp_fn += 1

        if pred_ic == "strong_inferred" and gold_ic == "strong_inferred":
            si_tp += 1
        elif pred_ic == "strong_inferred" and gold_ic != "strong_inferred":
            si_fp += 1
        elif pred_ic != "strong_inferred" and gold_ic == "strong_inferred":
            si_fn += 1

        if agent.evidence_ok(v.get("problem_evidence") or v.get("evidence"), post):
            ev_valid += 1
        if (v.get("solution_fit", 0.0) >= 5.5) == gold_qual:
            sol_fit_ok += 1

    def _prf(t, f_p, f_n):
        prec = round(t / (t + f_p), 4) if (t + f_p) else 0.0
        rec = round(t / (t + f_n), 4) if (t + f_n) else 0.0
        return prec, rec

    q_prec, q_rec = _prf(tp, fp, fn)
    e_prec, e_rec = _prf(exp_tp, exp_fp, exp_fn)
    s_prec, s_rec = _prf(si_tp, si_fp, si_fn)

    return {
        "total_examples": len(rows),
        "needs_human_review_count": needs_review_count,
        "qualification_precision": q_prec,
        "qualification_recall": q_rec,
        "explicit_precision": e_prec,
        "explicit_recall": e_rec,
        "strong_inferred_precision": s_prec,
        "strong_inferred_recall": s_rec,
        "evidence_accuracy": round(ev_valid / max(1, len(rows)), 4),
        "solution_fit_accuracy": round(sol_fit_ok / max(1, len(rows)), 4),
        "false_positive_rate": round(fp / max(1, fp + tn), 4),
        "recall_by_strategy": dict(strat_recall),
    }


if __name__ == "__main__":
    ds = Path(__file__).resolve().parent / "datasets" / "sample_eval.jsonl"
    print(json.dumps(evaluate_dataset(ds), indent=2))
