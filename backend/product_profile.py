from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Optional


DEFAULT_AMBIGUOUS_NAMES = {"clay", "apollo", "drip", "reach", "close", "drift", "gong", "lusha", "hunter"}


def normalize_competitor_entry(raw: dict[str, Any]) -> dict[str, Any]:
    name = str(raw.get("name") or "").strip()
    category = str(raw.get("category") or "direct").strip().lower()
    if category not in ("direct", "adjacent"):
        category = "direct"
    aliases = [str(a).strip() for a in (raw.get("aliases") or []) if str(a).strip()]
    if name and name not in aliases:
        aliases = [name] + aliases
    # Add common domain/lowercase variants
    clean_lower = re.sub(r"\.(io|com|ai|co|app)$", "", name.lower()).strip()
    if clean_lower and len(clean_lower) >= 3 and clean_lower not in [a.lower() for a in aliases]:
        aliases.append(clean_lower)

    ambiguous = bool(raw.get("ambiguous")) or (clean_lower in DEFAULT_AMBIGUOUS_NAMES) or (len(clean_lower) <= 4)
    return {
        "name": name,
        "category": category,
        "aliases": list(dict.fromkeys(aliases)),
        "relevant_capabilities": [str(c).strip() for c in (raw.get("relevant_capabilities") or []) if str(c).strip()],
        "ambiguous": ambiguous,
        "context_terms": [
            str(t).strip().lower()
            for t in (raw.get("context_terms") or ["software", "tool", "automation", "outreach", "linkedin", "email", "crm", "campaign", "account", "pricing", "alternative", "switch"])
            if str(t).strip()
        ],
    }


def normalize_competitor_database(raw_list: list[Any], own_product_name: str = "", own_host: str = "") -> list[dict[str, Any]]:
    own_tokens = set()
    if own_product_name:
        first_word = re.split(r"\s+", own_product_name.strip())[0].lower()
        if len(first_word) >= 3:
            own_tokens.add(re.sub(r"[^a-z0-9]", "", first_word))
    if own_host:
        host_stem = own_host.lower().split(".")[0]
        if len(host_stem) >= 3:
            own_tokens.add(re.sub(r"[^a-z0-9]", "", host_stem))
    seen = set()
    entries = []
    for item in raw_list or []:
        if isinstance(item, str):
            item = {"name": item, "category": "direct"}
        if not isinstance(item, dict) or not item.get("name"):
            continue
        norm = normalize_competitor_entry(item)
        key = re.sub(r"[^a-z0-9]", "", norm["name"].lower())
        if key in own_tokens:
            continue
        if key not in seen:
            seen.add(key)
            entries.append(norm)
    return entries


def detect_competitors_in_text(text: str, competitor_db: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """
    Recognize competitor names and aliases in posts or comments while avoiding false matches
    when a competitor name is short or ambiguous (e.g. 'Clay', 'Apollo').
    """
    if not text or not competitor_db:
        return []
    text_l = text.lower()
    matches = []
    for comp in competitor_db:
        matched_alias = None
        for alias in comp.get("aliases", []):
            if not alias or len(alias) < 3:
                continue
            pat = re.compile(r"(?<![A-Za-z0-9_])" + re.escape(alias.lower()) + r"(?![A-Za-z0-9_])", re.I)
            if pat.search(text):
                matched_alias = alias
                break
        if not matched_alias:
            continue
        if comp.get("ambiguous"):
            ctx_terms = comp.get("context_terms") or []
            if not any(term in text_l for term in ctx_terms):
                continue
        matches.append({
            "name": comp["name"],
            "category": comp["category"],
            "matched_alias": matched_alias,
        })
    return matches


def normalize_product_profile(raw: dict[str, Any]) -> dict[str, Any]:
    """Build structured ProductProfile replacing single narrow specific_problem."""
    raw_caps = raw.get("core_capabilities") or []
    capabilities: list[dict[str, Any]] = []
    for cap in raw_caps:
        if isinstance(cap, str):
            capabilities.append({
                "name": cap.strip(),
                "description": cap.strip(),
                "problems_solved": [],
                "buyer_phrases": [cap.strip()],
            })
        elif isinstance(cap, dict) and cap.get("name"):
            capabilities.append({
                "name": str(cap.get("name", "")).strip(),
                "description": str(cap.get("description") or cap.get("name") or "").strip(),
                "problems_solved": [str(p).strip() for p in (cap.get("problems_solved") or []) if str(p).strip()],
                "buyer_phrases": [str(b).strip() for b in (cap.get("buyer_phrases") or []) if str(b).strip()],
            })

    return {
        "product_name": str(raw.get("product_name") or raw.get("product") or "").strip(),
        "product_description": str(raw.get("product_description") or raw.get("product") or "").strip(),
        "core_capabilities": capabilities,
        "features": [str(f).strip() for f in (raw.get("features") or []) if str(f).strip()],
        "problems_by_feature": raw.get("problems_by_feature") if isinstance(raw.get("problems_by_feature"), dict) else {},
        "relevant_workflows": [str(w).strip() for w in (raw.get("relevant_workflows") or []) if str(w).strip()],
        "ideal_customer_profiles": [str(i).strip() for i in (raw.get("ideal_customer_profiles") or []) if str(i).strip()],
        "potential_buyer_roles": [str(r).strip() for r in (raw.get("potential_buyer_roles") or []) if str(r).strip()],
        "not_buyers": [str(n).strip() for n in (raw.get("not_buyers") or []) if str(n).strip()],
    }


def generate_structured_queries(profile: dict[str, Any], competitor_db: list[dict[str, Any]], max_queries: int = 16) -> dict[str, list[str]]:
    """
    Generate categorized search queries from product capabilities and discovered competitors.
    """
    capability_queries: list[str] = []
    buyer_intent_queries: list[str] = []
    competitor_queries: list[str] = []

    for cap in profile.get("core_capabilities", [])[:6]:
        name = cap.get("name", "").strip()
        if name:
            capability_queries.append(f"best {name} tools")
            buyer_intent_queries.append(f"looking for {name} software")
        for phrase in (cap.get("buyer_phrases") or [])[:2]:
            if len(phrase) >= 6:
                buyer_intent_queries.append(phrase)

    for comp in competitor_db[:6]:
        cname = comp["name"]
        if comp.get("category") == "direct":
            competitor_queries.append(f"alternatives to {cname}")
            competitor_queries.append(f"switch from {cname}")
            competitor_queries.append(f"{cname} issues OR restrictions OR frustrated")
        else:
            competitor_queries.append(f"{cname} alternative")

    all_queries = list(dict.fromkeys(
        buyer_intent_queries[:5] + competitor_queries[:6] + capability_queries[:5]
    ))[:max_queries]

    return {
        "capability_queries": list(dict.fromkeys(capability_queries)),
        "buyer_intent_queries": list(dict.fromkeys(buyer_intent_queries)),
        "competitor_queries": list(dict.fromkeys(competitor_queries)),
        "all_queries": all_queries,
    }


def save_product_and_competitors(
    out_dir: Path,
    profile: dict[str, Any],
    competitor_db: list[dict[str, Any]],
) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "product_profile.json").write_text(json.dumps(profile, indent=2), encoding="utf-8")
    (out_dir / "competitor_database.json").write_text(json.dumps(competitor_db, indent=2), encoding="utf-8")


def load_editable_competitors(path: Path) -> Optional[list[dict[str, Any]]]:
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, list):
            return normalize_competitor_database(data)
    except Exception:
        return None
    return None
