"""
run_context.py — Per-run isolated state, structured JSONL event stream,
complete candidate decision ledger, configurable sensitivity policy, and shared provider limiter.
"""
from __future__ import annotations

import json
import re
import threading
import time
import uuid
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Optional

from security import redact_secrets


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


DEFAULT_SENSITIVE_CATEGORIES: dict[str, re.Pattern[str]] = {
    "self_harm": re.compile(r"\b(suicid\w+|self[- ]harm|kill myself|end my life)\b", re.I),
    "abuse_violence": re.compile(r"\b(abus(e|ed|ive)|assault\w*|domestic violence)\b", re.I),
    "severe_medical_crisis": re.compile(
        r"\b(cancer|chemo\w*|heart failure|terminal(ly)?|hospice|overdose|miscarriage)\b", re.I
    ),
    "bereavement": re.compile(r"\b(funeral|passed away|bereave\w*|grie(f|ving))\b", re.I),
    "addiction_crisis": re.compile(r"\b(rehab|addict\w*|relaps\w*)\b", re.I),
    "financial_legal_distress": re.compile(r"\b(bankrupt\w*|evict\w*|homeless|divorc\w*)\b", re.I),
}


@dataclass
class SensitivityPolicy:
    """
    Product-aware sensitivity policy.
    Always protects severe personal crises (self-harm, abuse, severe medical crisis, addiction)
    while allowing configurable exemptions for legal/financial/health-adjacent B2B products.
    """
    enabled_categories: tuple[str, ...] = (
        "self_harm",
        "abuse_violence",
        "severe_medical_crisis",
        "bereavement",
        "addiction_crisis",
        "financial_legal_distress",
    )
    allowed_adjacent_categories: tuple[str, ...] = ()
    product_exclusions: tuple[str, ...] = ()
    require_human_review_for_adjacent: bool = True

    def evaluate(self, text: str) -> dict[str, Any]:
        content = text or ""
        matched_cats = []
        for cat in self.enabled_categories:
            pat = DEFAULT_SENSITIVE_CATEGORIES.get(cat)
            if pat and pat.search(content):
                matched_cats.append(cat)

        for term in self.product_exclusions:
            if term and term.lower() in content.lower():
                return {
                    "sensitivity_status": "excluded_product_policy",
                    "excluded": True,
                    "human_review_required": False,
                    "matched_categories": [f"product_exclusion:{term}"],
                    "exclusion_reason": f"Matches product-specific exclusion: {term}",
                }

        if not matched_cats:
            return {
                "sensitivity_status": "clear",
                "excluded": False,
                "human_review_required": False,
                "matched_categories": [],
                "exclusion_reason": "",
            }

        # Severe crisis categories are never eligible for outreach
        hard_block = {"self_harm", "abuse_violence", "severe_medical_crisis", "addiction_crisis"}
        if any(c in hard_block for c in matched_cats):
            return {
                "sensitivity_status": "excluded_sensitive_crisis",
                "excluded": True,
                "human_review_required": False,
                "matched_categories": matched_cats,
                "exclusion_reason": f"Protected crisis/vulnerable category: {', '.join(matched_cats)}",
            }

        # Adjacent categories (e.g. financial_legal_distress) can be allowed for matching domains
        if all(c in self.allowed_adjacent_categories for c in matched_cats):
            return {
                "sensitivity_status": "allowed_with_review" if self.require_human_review_for_adjacent else "allowed_adjacent",
                "excluded": False,
                "human_review_required": self.require_human_review_for_adjacent,
                "matched_categories": matched_cats,
                "exclusion_reason": "",
            }

        return {
            "sensitivity_status": "excluded_sensitive",
            "excluded": True,
            "human_review_required": False,
            "matched_categories": matched_cats,
            "exclusion_reason": f"Sensitive category policy: {', '.join(matched_cats)}",
        }


class EventEmitter:
    """Thread-safe JSONL structured event stream emitter."""

    def __init__(
        self,
        run_id: str,
        events_path: Optional[Path] = None,
        callback: Optional[Callable[[dict[str, Any]], None]] = None,
    ) -> None:
        self.run_id = run_id
        self.events_path = Path(events_path) if events_path else None
        self.callback = callback
        self._lock = threading.Lock()
        self.events: list[dict[str, Any]] = []
        if self.events_path:
            self.events_path.parent.mkdir(parents=True, exist_ok=True)

    def emit(self, event_type: str, stage: str, payload: Optional[dict[str, Any]] = None) -> dict[str, Any]:
        safe_payload = json.loads(redact_secrets(json.dumps(payload or {}, default=str)))
        evt = {
            "event_id": uuid.uuid4().hex[:12],
            "run_id": self.run_id,
            "timestamp": _utc_now_iso(),
            "event_type": event_type,
            "stage": stage,
            "payload": safe_payload,
        }
        with self._lock:
            self.events.append(evt)
            if self.events_path:
                with self.events_path.open("a", encoding="utf-8") as f:
                    f.write(json.dumps(evt) + "\n")
        if self.callback:
            try:
                self.callback(evt)
            except Exception:
                pass
        return evt


class CandidateDecisionLedger:
    """
    Records every candidate decision across all pipeline stages for full auditability,
    loss tracking, and ground-truth evaluation.
    """

    def __init__(self, ledger_path: Optional[Path] = None) -> None:
        self.ledger_path = Path(ledger_path) if ledger_path else None
        self._lock = threading.Lock()
        self.records: list[dict[str, Any]] = []
        if self.ledger_path:
            self.ledger_path.parent.mkdir(parents=True, exist_ok=True)

    def record(
        self,
        candidate_id: str,
        stage: str,
        decision: str,
        rejection_reason: Optional[str] = None,
        original_evidence: Optional[str] = None,
        retrieval_strategies: Optional[list[str]] = None,
        model_provider: Optional[str] = None,
        processing_status: str = "completed",
        extra: Optional[dict[str, Any]] = None,
    ) -> dict[str, Any]:
        entry = {
            "candidate_id": str(candidate_id),
            "stage": stage,
            "decision": decision,
            "rejection_reason": rejection_reason or "",
            "original_evidence": (original_evidence or "")[:300],
            "retrieval_strategies": list(retrieval_strategies or []),
            "timestamp": _utc_now_iso(),
            "model_provider": model_provider or "",
            "processing_status": processing_status,
        }
        if extra:
            entry["extra"] = extra
        with self._lock:
            self.records.append(entry)
            if self.ledger_path:
                with self.ledger_path.open("a", encoding="utf-8") as f:
                    f.write(json.dumps(entry, default=str) + "\n")
        return entry

    def summary_by_stage(self) -> dict[str, dict[str, int]]:
        with self._lock:
            out: dict[str, Counter] = {}
            for rec in self.records:
                st = rec["stage"]
                out.setdefault(st, Counter())[rec["decision"]] += 1
            return {k: dict(v) for k, v in out.items()}


class SharedProviderLimiter:
    """
    Thread-safe shared provider-level rate-limit & dead-model state
    shared across concurrent runs in the same process.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._pair_cooldown: dict[tuple[str, str], float] = {}
        self._dead_models: set[str] = set()
        self.gemini_sem = threading.Semaphore(4)
        self.cloudflare_sem = threading.Semaphore(2)

    def is_dead(self, model_name: str) -> bool:
        with self._lock:
            return model_name in self._dead_models

    def mark_dead(self, model_name: str) -> None:
        with self._lock:
            self._dead_models.add(model_name)

    def get_cooldown(self, key_name: str, model_name: str) -> float:
        with self._lock:
            return self._pair_cooldown.get((key_name, model_name), 0.0)

    def set_cooldown(self, key_name: str, model_name: str, until_ts: float) -> None:
        with self._lock:
            self._pair_cooldown[(key_name, model_name)] = until_ts

    def clear_cooldown(self, key_name: str, model_name: str) -> None:
        with self._lock:
            self._pair_cooldown.pop((key_name, model_name), None)

    def reset(self) -> None:
        with self._lock:
            self._pair_cooldown.clear()
            self._dead_models.clear()


_SHARED_LIMITER = SharedProviderLimiter()


class RunTelemetry:
    """Thread-safe per-run tracker for HTTP AI requests, failures, and costs."""

    def __init__(self, run_id: Optional[str] = None) -> None:
        self.run_id = run_id or uuid.uuid4().hex[:12]
        self.events: list[dict[str, Any]] = []
        self.cf_quota_interrupted = False
        self.run_cost_limit_reached = False
        self.pass1_batches: list[dict[str, Any]] = []
        self._lock = threading.Lock()

    def record(
        self,
        stage: str,
        provider: str,
        model: str,
        input_tokens: Optional[int] = None,
        output_tokens: Optional[int] = None,
        estimated_neurons: float = 0.0,
        success: bool = False,
        fallback_reason: Optional[str] = None,
        tokens_estimated: bool = False,
    ) -> None:
        with self._lock:
            self.events.append({
                "run_id": self.run_id,
                "stage": stage,
                "provider": provider,
                "model": model,
                "input_tokens": input_tokens,
                "output_tokens": output_tokens,
                "tokens_estimated": tokens_estimated,
                "estimated_neurons": round(float(estimated_neurons or 0.0), 3),
                "success": bool(success),
                "fallback_reason": redact_secrets(str(fallback_reason or "")) if fallback_reason else None,
            })

    def record_pass1_batch(
        self, batch_index: int, status: str, candidate_ids: list[str], retries: int = 0, reason: str = ""
    ) -> None:
        with self._lock:
            self.pass1_batches.append({
                "batch_index": batch_index,
                "status": status,
                "candidate_count": len(candidate_ids),
                "candidate_ids": list(candidate_ids),
                "retries": retries,
                "reason": reason,
            })

    def mark_quota_interrupted(self) -> None:
        with self._lock:
            self.cf_quota_interrupted = True

    def mark_run_cost_limit(self) -> None:
        with self._lock:
            self.run_cost_limit_reached = True

    def summary(self, budget_tracker=None) -> dict[str, Any]:
        with self._lock:
            events_copy = list(self.events)
            interrupted = self.cf_quota_interrupted
            run_cap_hit = self.run_cost_limit_reached
            p1_batches = list(self.pass1_batches)
        gemini_reqs = [e for e in events_copy if e["provider"] == "gemini"]
        cf_reqs = [e for e in events_copy if e["provider"] == "cloudflare"]
        by_stage = Counter(e["stage"] for e in events_copy)
        actual_models = sorted({
            f"{e['provider']}:{e['model']}"
            for e in events_copy
            if e["success"] and e["model"]
        })
        in_tok = sum(e["input_tokens"] or 0 for e in events_copy)
        out_tok = sum(e["output_tokens"] or 0 for e in events_copy)
        cf_neurons = round(sum(e["estimated_neurons"] for e in cf_reqs), 2)
        remaining = budget_tracker.remaining() if budget_tracker else None
        p1_failed_candidates = sum(
            b["candidate_count"] for b in p1_batches if b["status"] in ("failed", "unavailable")
        )
        return {
            "run_id": self.run_id,
            "gemini_requests": len(gemini_reqs),
            "cloudflare_requests": len(cf_reqs),
            "requests_per_stage": dict(by_stage),
            "actual_models_used": actual_models,
            "total_input_tokens": in_tok,
            "total_output_tokens": out_tok,
            "estimated_cloudflare_neurons": cf_neurons,
            "remaining_local_cf_budget": round(remaining, 2) if remaining is not None else None,
            "fell_back_to_cloudflare": any(e["success"] for e in cf_reqs),
            "interrupted_by_quota": interrupted,
            "run_cost_limit_reached": run_cap_hit,
            "pass1_batches": p1_batches,
            "pass1_unresolved_candidates": p1_failed_candidates,
        }


@dataclass
class RunContext:
    """Isolated per-run execution context eliminating shared mutable globals across runs."""
    run_id: str
    product_id: str
    brain_pref: str = "auto"
    active_brain: str = "gemini"
    gemini_model: str = "gemini-3.8-flash"
    telemetry: RunTelemetry = field(default_factory=RunTelemetry)
    quota_store: Any = None
    max_run_neurons: float = 1500.0
    run_neurons_used: float = 0.0
    current_stage: str = "init"
    cancelled: threading.Event = field(default_factory=threading.Event)
    search_config: dict[str, Any] = field(default_factory=dict)
    sensitivity_policy: SensitivityPolicy = field(default_factory=SensitivityPolicy)
    event_emitter: Optional[EventEmitter] = None
    decision_ledger: Optional[CandidateDecisionLedger] = None
    checkpoint_store: Any = None
    product_memory: Any = None
    cache: Any = None
    errors: set[str] = field(default_factory=set)
    archive_freshness: list[dict[str, Any]] = field(default_factory=list)
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def can_spend_run_neurons(self, amount: float) -> bool:
        with self._lock:
            return (self.run_neurons_used + float(amount)) <= self.max_run_neurons

    def record_run_neurons(self, amount: float) -> None:
        with self._lock:
            self.run_neurons_used = round(self.run_neurons_used + float(amount), 4)

    def add_error(self, msg: str) -> None:
        with self._lock:
            self.errors.add(redact_secrets(msg))

    def emit(self, event_type: str, payload: Optional[dict[str, Any]] = None) -> None:
        if self.event_emitter:
            self.event_emitter.emit(event_type, self.current_stage, payload)
