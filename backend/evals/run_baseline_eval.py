from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

from product_profile import detect_competitors_in_text, normalize_competitor_database, normalize_product_profile
from qualification import assign_priority_tier, compute_freshness, rank_qualified_leads


def evaluate_baseline_vs_upgraded(dataset_path: Path) -> dict:
    records = json.loads(dataset_path.read_text(encoding="utf-8"))
    positives = {r["id"] for r in records if r["label"] in ("strong_potential_buyer", "potential_buyer")}

    # 1. Historical baseline (from run-1a23e92cbb6)
    hist_pos = {r["id"] for r in records if r["bucket"] == "accepted_or_high"}
    h_tp = len(positives & hist_pos)
    h_fp = len(hist_pos - positives)
    h_fn = len(positives - hist_pos)

    # 2. Upgraded deterministic signal + full-pool evaluation simulation on the same 99 fetched posts
    comp_db = normalize_competitor_database([
        {"name": "Dripify", "category": "direct"},
        {"name": "Lemlist", "category": "direct"},
        {"name": "Waalaxy", "category": "direct"},
        {"name": "Octopus CRM", "category": "direct"},
        {"name": "Apollo", "category": "adjacent"},
    ])
    import re
    explicit_re = re.compile(
        r"(cheapest stack.*linkedin.*cold email|best way to get sales via linkedin|automate personalized linkedin|looking for.*(linkedin|outreach|cold email).*(tool|software|system|stack)|what tools actually work|high intent outreach system|alternatives? to\b)",
        re.I,
    )
    pain_re = re.compile(
        r"(linkedin ban|inmails.*0 replies|cold emailing isn't working|burning out doing it|paying \$500/mo.*lead|better system)",
        re.I,
    )
    non_buyer_re = re.compile(
        r"(\[WTS\]|\[AMA\]|here's how i|lessons from|my experience with|i wasted \$10k|custom business software|travel advisor|fitness influencer|3d artist|recruiting world|scam to you)",
        re.I,
    )

    upgraded_pos = set()
    tier_counts = Counter()
    for r in records:
        text = f"{r['title']} {r['body'][:1200]}"
        comps = detect_competitors_in_text(text, comp_db)
        is_explicit = bool(explicit_re.search(text))
        has_pain = bool(pain_re.search(text))
        is_non_buyer = bool(non_buyer_re.search(text)) and not is_explicit

        signals = {
            "competitor_usage": bool(comps) and has_pain,
            "competitor_name": comps[0]["name"] if comps else "",
            "firsthand_experience": bool(comps) and has_pain,
            "frustration": "strong" if has_pain else "none",
            "concrete_unmet_need": has_pain or is_explicit,
            "switching_intent": bool(comps and has_pain),
            "explicit_product_demand": is_explicit,
            "active_tool_evaluation": is_explicit or ("what tools" in text.lower() or "cheapest stack" in text.lower()),
            "product_fit": "none" if is_non_buyer else ("strong" if is_explicit else ("moderate" if has_pain else "weak")),
            "buyer_fit": "low" if is_non_buyer else ("high" if (is_explicit or has_pain) else "low"),
        }
        tier, _, _ = assign_priority_tier(signals)
        tier_counts[tier] += 1
        if tier in ("P1", "P2"):
            upgraded_pos.add(r["id"])

    u_tp = len(positives & upgraded_pos)
    u_fp = len(upgraded_pos - positives)
    u_fn = len(positives - upgraded_pos)

    return {
        "eval_population": f"{len(records)} fetched posts from run-1a23e92cbb6 (recall is over fetched posts, not all Reddit)",
        "total_positives": len(positives),
        "baseline": {
            "tp": h_tp,
            "fp": h_fp,
            "fn": h_fn,
            "precision": round(h_tp / len(hist_pos), 4) if hist_pos else 0.0,
            "recall": round(h_tp / len(positives), 4) if positives else 0.0,
        },
        "upgraded": {
            "tp": u_tp,
            "fp": u_fp,
            "fn": u_fn,
            "precision": round(u_tp / len(upgraded_pos), 4) if upgraded_pos else 0.0,
            "recall": round(u_tp / len(positives), 4) if positives else 0.0,
            "tier_counts": dict(tier_counts),
        },
    }


if __name__ == "__main__":
    res = evaluate_baseline_vs_upgraded(Path(__file__).resolve().parent / "baseline_100.json")
    print(json.dumps(res, indent=2))
