from __future__ import annotations

import re
import time
from datetime import datetime, timezone
from typing import Any, Optional

DEFAULT_FRESHNESS_THRESHOLDS = {
    "very_fresh_days": 3.0,
    "fresh_days": 7.0,
    "recent_days": 14.0,
    "aging_days": 30.0,
    "old_days": 90.0,
}


def compute_freshness(
    created_utc: float,
    retrieved_at: Optional[float] = None,
    thresholds: Optional[dict[str, float]] = None,
) -> dict[str, Any]:
    """
    Compute age_days and freshness_category from the original post/comment created_utc
    (never from retrieved_at). Comments use their own created_utc.
    """
    th = thresholds or DEFAULT_FRESHNESS_THRESHOLDS
    now_ts = retrieved_at if retrieved_at is not None else time.time()
    if not created_utc or created_utc <= 0:
        return {"age_days": 9999.0, "freshness_category": "Stale", "created_iso": ""}

    age_days = max(0.0, (now_ts - float(created_utc)) / 86400.0)
    if age_days <= th["very_fresh_days"]:
        cat = "Very fresh"
    elif age_days <= th["fresh_days"]:
        cat = "Fresh"
    elif age_days <= th["recent_days"]:
        cat = "Recent"
    elif age_days <= th["aging_days"]:
        cat = "Aging"
    elif age_days <= th["old_days"]:
        cat = "Old"
    else:
        cat = "Stale"

    created_iso = datetime.fromtimestamp(float(created_utc), timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    return {"age_days": round(age_days, 2), "freshness_category": cat, "created_iso": created_iso}


def normalize_dedup_title(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (title or "").lower()).strip()


def deduplicate_records(records: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """
    Deduplicate across both IDs and crossposts/reposts (same author + normalized title,
    or identical normalized title within 48h). Returns (unique_records, duplicates).
    """
    unique: list[dict[str, Any]] = []
    dups: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    seen_author_title: set[tuple[str, str]] = set()
    seen_title_day: set[tuple[str, int]] = set()

    for rec in records:
        rid = str(rec.get("id") or "")
        author = str(rec.get("author") or "").strip().lower()
        ntitle = normalize_dedup_title(rec.get("title", ""))
        day_bucket = int(float(rec.get("created") or 0) // (2 * 86400))

        is_dup = False
        if rid and rid in seen_ids:
            is_dup = True
        elif rec.get("source_type", "post") == "post" and author and ntitle:
            if (author, ntitle) in seen_author_title:
                is_dup = True
            elif len(ntitle) >= 20 and (ntitle, day_bucket) in seen_title_day:
                is_dup = True

        if is_dup:
            dups.append(rec)
            continue

        if rid:
            seen_ids.add(rid)
        if rec.get("source_type", "post") == "post" and author and ntitle:
            seen_author_title.add((author, ntitle))
            if len(ntitle) >= 20:
                seen_title_day.add((ntitle, day_bucket))
        unique.append(rec)

    return unique, dups



SWITCHING_PHRASE_RE = re.compile(
    r"\b(switch(?:ing)?\s+from|mov(?:e|ing)\s+(?:away\s+)?from|leav(?:e|ing)|replac(?:e|ing)|cancel(?:ling)?|alternatives?\s+to|drop\s+|ditch(?:ing)?)\b",
    re.I,
)


def enforce_author_signal_grounding(
    cand: dict[str, Any],
    signals: dict[str, Any],
    competitor_db: list[dict[str, Any]],
    own_product_name: str = "",
    own_host: str = "",
) -> dict[str, Any]:
    """
    Deterministically enforce author-level attribution:
    - Never allow own product/host to be labeled as a competitor.
    - Never allow competitor_name / competitor_usage unless verified in the author's OWN text.
    - Gate switching_intent on verified competitor usage or explicit replacement wording in author's OWN text.
    """
    out = dict(signals)
    author_text = (
        str(cand.get("body") or "")
        if cand.get("source_type") == "comment"
        else f"{cand.get('title', '')} {cand.get('body', '')}"
    )
    notes: list[str] = []

    comp_name = str(out.get("competitor_name") or "").strip()
    own_stems = set()
    if own_product_name:
        w = re.sub(r"[^a-z0-9]", "", re.split(r"\s+", own_product_name.strip())[0].lower())
        if len(w) >= 3:
            own_stems.add(w)
    if own_host:
        h = re.sub(r"[^a-z0-9]", "", own_host.lower().split(".")[0])
        if len(h) >= 3:
            own_stems.add(h)

    if comp_name:
        comp_stem = re.sub(r"[^a-z0-9]", "", comp_name.lower())
        if comp_stem in own_stems:
            out["competitor_usage"] = False
            out["competitor_name"] = ""
            out["firsthand_experience"] = False
            out["frustration"] = "none"
            out["switching_intent"] = False
            notes.append("Target product name excluded from competitor_name.")
            comp_name = ""

    if comp_name:
        aliases = [comp_name]
        for entry in competitor_db or []:
            if entry.get("name", "").lower() == comp_name.lower():
                aliases = entry.get("aliases") or [comp_name]
                break
        verified = any(
            re.search(r"(?<![A-Za-z0-9_])" + re.escape(a) + r"(?![A-Za-z0-9_])", author_text, re.I)
            for a in aliases if a and len(a) >= 3
        )
        if not verified:
            out["competitor_usage"] = False
            out["competitor_name"] = ""
            out["firsthand_experience"] = False
            out["frustration"] = "none"
            out["switching_intent"] = False
            notes.append(f"Competitor '{comp_name}' not verified in author's own text.")
    elif out.get("competitor_usage"):
        out["competitor_usage"] = False
        out["firsthand_experience"] = False
        out["switching_intent"] = False
        notes.append("competitor_usage cleared because no competitor_name was identified in author's text.")

    if out.get("switching_intent"):
        if not out.get("competitor_usage") and not SWITCHING_PHRASE_RE.search(author_text):
            out["switching_intent"] = False
            notes.append("switching_intent cleared (no verified competitor usage or replacement phrase in author's text).")

    if notes:
        out["qualification_note"] = " ".join(notes)
    return out


def assign_priority_tier(signals: dict[str, Any]) -> tuple[str, list[str], str]:
    """
    Strict deterministic priority tier assignment from structured extracted signals.
    Rejects out-of-scope/adjacent-only topics and generic ICP-only founders without buying signals.
    Returns (priority_tier, buying_signals_detected, rule_reason).
    """
    comp_use = bool(signals.get("competitor_usage"))
    firsthand = bool(signals.get("firsthand_experience"))
    frustration = str(signals.get("frustration") or "none").strip().lower()
    unmet_need = bool(signals.get("concrete_unmet_need"))
    switching = bool(signals.get("switching_intent"))
    explicit_demand = bool(signals.get("explicit_product_demand"))
    active_eval = bool(signals.get("active_tool_evaluation"))
    product_fit = str(signals.get("product_fit") or "none").strip().lower()
    buyer_fit = str(signals.get("buyer_fit") or "none").strip().lower()
    boundary = str(signals.get("product_boundary_fit") or "core_fit").strip().lower()
    matched_feature = str(signals.get("matched_feature") or signals.get("product_capability_match") or "").strip()

    detected: list[str] = []
    if comp_use and firsthand and (frustration in ("moderate", "strong") or unmet_need or switching):
        detected.append("Signal A: Competitor Usage & Friction")
    if explicit_demand and product_fit in ("strong", "moderate"):
        detected.append("Signal B: Explicit Product Demand")
    if active_eval:
        detected.append("Signal C: Active Solution Evaluation")

    has_feat_field = ("matched_feature" in signals) or ("product_capability_match" in signals)
    if boundary in ("out_of_scope", "adjacent_only") or (has_feat_field and matched_feature.lower() in ("", "none", "n/a")):
        return "Rejected", detected, f"Out of product boundary ({boundary}, matched_feature={matched_feature or 'none'})"

    if product_fit in ("none", "weak") or buyer_fit in ("none", "low"):
        return "Rejected", detected, f"Insufficient fit (product_fit={product_fit}, buyer_fit={buyer_fit})"

    # P1 — Strong buyer: high-conviction competitor dissatisfaction/switching OR explicit core capability demand + active buying intent
    if comp_use and firsthand and frustration == "strong" and (switching or unmet_need) and product_fit == "strong":
        return "P1", detected, "Existing competitor user with strong firsthand dissatisfaction and switching/unmet need"
    if explicit_demand and product_fit == "strong" and buyer_fit in ("high", "medium") and (active_eval or switching or unmet_need):
        return "P1", detected, "Explicit demand for core capability with strong product fit and active buying intent"

    # P2 — Potential buyer: active tool evaluation, explicit capability demand, or firsthand competitor friction
    if (active_eval or explicit_demand) and product_fit in ("strong", "moderate") and buyer_fit in ("high", "medium"):
        return "P2", detected, "Active tool evaluation or explicit capability demand with solid product fit"
    if comp_use and firsthand and (frustration in ("moderate", "strong") or unmet_need) and product_fit in ("strong", "moderate"):
        return "P2", detected, "Firsthand competitor usage with concrete limitation/friction and relevant product fit"

    # P3 — Adjacent opportunity (stored separately from final P1/P2 leads)
    if product_fit in ("strong", "moderate") and buyer_fit in ("high", "medium") and detected:
        return "P3", detected, "Adjacent fit with partial signal but insufficient active buying intent"

    return "Rejected", detected, "No active buying signal (ICP fit alone does not qualify)"


def format_profile_context(profile: dict[str, Any], competitor_db: list[dict[str, Any]], audience: str) -> str:
    caps = []
    for c in profile.get("core_capabilities", [])[:8]:
        phrases = ", ".join(c.get("buyer_phrases", [])[:3])
        caps.append(f"- {c['name']}: {c.get('description', '')} (buyer phrases: {phrases})")
    features = ", ".join(profile.get("features", [])[:12])
    direct_comps = [c["name"] for c in competitor_db if c.get("category") == "direct"][:10]
    adj_comps = [c["name"] for c in competitor_db if c.get("category") == "adjacent"][:8]
    return (
        f"PRODUCT: {profile.get('product_description', '')}\n"
        f"ESTABLISHED FEATURES (ONLY cite these): {features or 'see capabilities below'}\n"
        f"ICPs: {'; '.join(profile.get('ideal_customer_profiles', []))}\n"
        f"BUYER ROLES: {'; '.join(profile.get('potential_buyer_roles', []))}\n"
        f"NOT BUYERS / OUT OF SCOPE: {'; '.join(profile.get('not_buyers', []))}\n"
        f"CORE CAPABILITIES:\n" + "\n".join(caps) + "\n"
        f"DIRECT COMPETITORS: {', '.join(direct_comps) or 'none'}\n"
        f"COMPLEMENTARY / ADJACENT TOOLS (not direct replacements unless workflow overlaps): {', '.join(adj_comps) or 'none'}\n"
        f"AUDIENCE: {audience}"
    )


def format_candidate_for_llm(cand: dict[str, Any], body_limit: int = 1800) -> str:
    if cand.get("source_type") == "comment":
        anc = f"\nPARENT COMMENT CONTEXT: {cand['ancestor_context']}" if cand.get("ancestor_context") else ""
        return (
            f"CANDIDATE TYPE: COMMENT in r/{cand.get('subreddit', '')}\n"
            f"COMMENT AUTHOR (evaluate THIS person ONLY): u/{cand.get('author', '')}\n"
            f"COMMENT TEXT: {cand.get('body', '')[:body_limit]}\n"
            f"--- CONTEXT ONLY (DO NOT attribute parent author's intent to commenter) ---\n"
            f"PARENT POST AUTHOR: u/{cand.get('parent_post_author', '')}\n"
            f"PARENT POST TITLE: {cand.get('parent_post_title', '')}\n"
            f"PARENT POST BODY: {cand.get('parent_post_body', '')[:600]}{anc}"
        )
    return (
        f"CANDIDATE TYPE: POST in r/{cand.get('subreddit', '')}\n"
        f"AUTHOR: u/{cand.get('author', '')}\n"
        f"TITLE: {cand.get('title', '')}\n"
        f"BODY: {cand.get('body', '')[:body_limit] or '(no body)'}"
    )


def build_pass1_prompt(profile: dict[str, Any], competitor_db: list[dict[str, Any]], audience: str, batch: list[dict[str, Any]]) -> tuple[str, str]:
    system = "You strictly screen Reddit posts and comments for concrete software buying signals. Return JSON only."
    lines = []
    for c in batch:
        if c.get("source_type") == "comment":
            snippet = f"[COMMENT by u/{c.get('author', '')} on '{c.get('parent_post_title', '')[:90]}'] {c.get('body', '')[:320]}"
        else:
            snippet = f"[POST by u/{c.get('author', '')}] {c.get('title', '')} | {c.get('body', '')[:280]}"
        lines.append(f"ID={c['id']} | r/{c.get('subreddit', '')} | {snippet}")

    user = (
        f"{format_profile_context(profile, competitor_db, audience)}\n\n"
        "STRICT SCREENING RULE:\n"
        "Set match=true ONLY if the candidate's OWN author shows a concrete buying signal for PRODUCT's actual capabilities:\n"
        "- Signal A: Firsthand usage + friction/limitation with a direct competitor or considering switching\n"
        "- Signal B: Explicit demand for one of PRODUCT's established capabilities\n"
        "- Signal C: Active tool evaluation, comparing tools, or asking which software/stack to buy\n"
        "Set match=false for:\n"
        "- Generic B2B founders/marketers merely asking how to get more customers or sharing milestones\n"
        "- Out-of-scope adjacent topics (pure email warmup, domain deliverability, Gmail bans, social listening, lead-data accuracy, Chrome RAM issues, event sponsorships)\n"
        "- Stories, bragging, hiring, or promotions.\n\n"
        "CANDIDATES:\n" + "\n".join(lines) + "\n\n"
        'Return ONLY JSON: {"results": [{"id": "<id>", "match": true/false, "signal_hint": "A|B|C|none"}]}'
    )
    return system, user


def build_pass2_prompt(profile: dict[str, Any], competitor_db: list[dict[str, Any]], audience: str, cand: dict[str, Any]) -> tuple[str, str]:
    system = (
        "You strictly verify software buying signals and product boundaries from Reddit posts/comments. "
        "Never confuse ICP fit with buying intent, and never invent product features. Return JSON only."
    )
    user = (
        f"{format_profile_context(profile, competitor_db, audience)}\n\n"
        f"{format_candidate_for_llm(cand)}\n\n"
        "STRICT QUALIFICATION RULES:\n"
        "1. Do NOT confuse ICP fit with buying intent: being a B2B founder or needing more customers is NOT enough.\n"
        "2. Respect product boundaries: if the author's actual need is outside PRODUCT's established features/capabilities "
        "(e.g., pure email warmup, domain management, social listening, lead data accuracy, Gmail account bans, in-person events), "
        "set product_boundary_fit='out_of_scope' and product_fit='weak'.\n"
        "3. Feature-Traceability Rule: 'matched_feature' MUST name an actual established capability/feature from PRODUCT above (or 'none'). "
        "'outreach_angle' MUST reference ONLY 'matched_feature' and the author's stated problem—never invent unestablished capabilities.\n"
        "4. Author isolation: never attribute a parent post author's intent to a commenter.\n\n"
        "Return JSON with exact keys:\n"
        '{\n'
        '  "competitor_usage": true/false,\n'
        '  "competitor_name": "<name or empty string>",\n'
        '  "firsthand_experience": true/false,\n'
        '  "frustration": "none"|"mild"|"moderate"|"strong",\n'
        '  "concrete_unmet_need": true/false,\n'
        '  "switching_intent": true/false,\n'
        '  "explicit_product_demand": true/false,\n'
        '  "active_tool_evaluation": true/false,\n'
        '  "matched_feature": "<exact capability/feature from PRODUCT or none>",\n'
        '  "product_boundary_fit": "core_fit"|"adjacent_only"|"out_of_scope",\n'
        '  "product_fit": "none"|"weak"|"moderate"|"strong",\n'
        '  "buyer_fit": "none"|"low"|"medium"|"high",\n'
        '  "evidence_quality": "low"|"medium"|"high",\n'
        '  "sensitive": true/false,\n'
        '  "evidence": "<exact verbatim substring copied from the candidate\'s own text, 5-20 words>",\n'
        '  "who": "<who the author is, max 12 words>",\n'
        '  "qualification_explanation": "<1-2 sentences explaining why they qualify or why rejected>",\n'
        '  "outreach_angle": "<1 helpful reply grounded ONLY in matched_feature + stated problem, or empty if rejected>",\n'
        '  "rejection_reason": "<if not qualified, clear structured reason; otherwise empty string>"\n'
        '}'
    )
    return system, user


def rank_qualified_leads(leads: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """
    Deterministic ranking:
    1. Priority tier (P1 < P2 < P3)
    2. Product/buyer fit within tier
    3. Recency (age_days ascending)
    4. Evidence quality
    """
    tier_order = {"P1": 0, "P2": 1, "P3": 2}
    pfit_order = {"strong": 0, "moderate": 1, "weak": 2, "none": 3}
    bfit_order = {"high": 0, "medium": 1, "low": 2, "none": 3}
    ev_order = {"high": 0, "medium": 1, "low": 2}

    ranked = sorted(
        leads,
        key=lambda l: (
            tier_order.get(l.get("priority_tier", "P3"), 9),
            pfit_order.get(str(l.get("product_fit", "none")).lower(), 9),
            bfit_order.get(str(l.get("buyer_fit", "none")).lower(), 9),
            float(l.get("age_days", 9999.0)),
            ev_order.get(str(l.get("evidence_quality", "low")).lower(), 9),
            -float(l.get("sim", 0.0)),
        ),
    )
    for idx, item in enumerate(ranked, 1):
        item["rank"] = idx
    return ranked


def build_final_lead_record(
    cand: dict[str, Any],
    signals: dict[str, Any],
    priority_tier: str,
    buying_signals_detected: list[str],
    freshness: dict[str, Any],
    validation_status: str,
) -> dict[str, Any]:
    tier_score_map = {"P1": 9, "P2": 7, "P3": 6}
    matched_feat = str(signals.get("matched_feature") or signals.get("product_capability_match") or "").strip()
    return {
        "rank": 0,
        "id": cand["id"],
        "source_id": cand.get("source_id", cand["id"]),
        "source_type": cand.get("source_type", "post"),
        "priority_tier": priority_tier,
        "lead_tier": "high" if priority_tier == "P1" else ("medium" if priority_tier == "P2" else "low"),
        "score": tier_score_map.get(priority_tier, 5),
        "sim": round(float(cand.get("sim", 0.0)), 4),
        "author": cand.get("author", ""),
        "subreddit": cand.get("subreddit", ""),
        "created_utc": cand.get("created", 0),
        "created": cand.get("created", 0),
        "date": freshness.get("created_iso", "")[:10],
        "age_days": freshness.get("age_days", 0.0),
        "freshness_category": freshness.get("freshness_category", "Unknown"),
        "url": cand.get("url", ""),
        "parent_post_id": cand.get("parent_post_id", ""),
        "parent_post_url": cand.get("parent_post_url", ""),
        "title": cand.get("title", ""),
        "body": cand.get("body", ""),
        "competitor_usage": bool(signals.get("competitor_usage")),
        "competitor_name": signals.get("competitor_name", ""),
        "firsthand_competitor_experience": bool(signals.get("firsthand_experience")),
        "frustration_severity": signals.get("frustration", "none"),
        "switching_intent": bool(signals.get("switching_intent")),
        "explicit_product_demand": bool(signals.get("explicit_product_demand")),
        "active_tool_evaluation": bool(signals.get("active_tool_evaluation")),
        "matched_feature": matched_feat,
        "product_capability_match": matched_feat,
        "product_boundary_fit": signals.get("product_boundary_fit", "core_fit"),
        "buying_signals_detected": buying_signals_detected,
        "product_fit": signals.get("product_fit", "none"),
        "buyer_fit": signals.get("buyer_fit", "none"),
        "evidence_quality": signals.get("evidence_quality", "low"),
        "evidence": signals.get("evidence", ""),
        "who": signals.get("who", ""),
        "qualification_explanation": signals.get("qualification_explanation", ""),
        "reason": signals.get("qualification_explanation", ""),
        "outreach_angle": signals.get("outreach_angle", ""),
        "qualification_note": signals.get("qualification_note", ""),
        "source_validation_status": validation_status,
        "intent": (
            "comparing_tools"
            if signals.get("active_tool_evaluation")
            else ("complaining" if signals.get("competitor_usage") and signals.get("frustration") in ("moderate", "strong") else "asking_for_help")
        ),
    }
