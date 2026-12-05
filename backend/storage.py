"""
storage.py — Shared Cloudflare quota storage (Supabase + local dev adapter),
run checkpointing/recovery, cross-run product memory, and versioned TTL caching.
"""
from __future__ import annotations

import hashlib
import json
import os
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

import requests


def _utc_today() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class QuotaStorageUnavailable(RuntimeError):
    """Raised when shared quota storage cannot be reached (fail-closed)."""


class LocalFileQuotaAdapter:
    """Thread-safe local JSON quota store for development & deterministic tests."""

    def __init__(self, path: Path, daily_budget: int = 4000) -> None:
        self.path = Path(path)
        self.daily_budget = max(0, int(daily_budget))
        self.circuit_open = False
        self.corrupted = False
        self._lock = threading.Lock()
        self._state = self._load()

    def _load(self) -> dict[str, Any]:
        today = _utc_today()
        if not self.path.exists():
            return {"utc_date": today, "estimated_neurons": 0.0, "requests": 0}
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(data, dict) or "utc_date" not in data or "estimated_neurons" not in data:
                raise ValueError("Invalid usage file structure")
            float(data["estimated_neurons"])
            int(data.get("requests", 0))
            if data.get("utc_date") == today:
                return {
                    "utc_date": today,
                    "estimated_neurons": float(data["estimated_neurons"]),
                    "requests": int(data.get("requests", 0)),
                }
            return {"utc_date": today, "estimated_neurons": 0.0, "requests": 0}
        except (ValueError, TypeError, OSError):
            self.circuit_open = True
            self.corrupted = True
            return {"utc_date": today, "estimated_neurons": float(self.daily_budget), "requests": 0}

    def _save_locked(self) -> None:
        if self.corrupted:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(f"{self.path.name}.{threading.get_ident()}.tmp")
        tmp.write_text(json.dumps(self._state, indent=2, default=lambda o: sorted(o) if isinstance(o, set) else str(o)), encoding="utf-8")
        tmp.replace(self.path)

    def _ensure_today_locked(self) -> None:
        if self.corrupted:
            return
        today = _utc_today()
        if self._state.get("utc_date") != today:
            self._state = {"utc_date": today, "estimated_neurons": 0.0, "requests": 0}
            self.circuit_open = False

    def used_today(self) -> float:
        with self._lock:
            self._ensure_today_locked()
            return float(self._state.get("estimated_neurons", 0.0))

    def remaining(self) -> float:
        with self._lock:
            if self.corrupted:
                return 0.0
            self._ensure_today_locked()
            return max(0.0, self.daily_budget - float(self._state.get("estimated_neurons", 0.0)))

    def reserve(self, estimated_neurons: float) -> bool:
        with self._lock:
            self._ensure_today_locked()
            if self.circuit_open or self.corrupted:
                return False
            used = float(self._state.get("estimated_neurons", 0.0))
            if used + float(estimated_neurons) > self.daily_budget:
                self.circuit_open = True
                return False
            self._state["estimated_neurons"] = round(used + float(estimated_neurons), 4)
            self._state["requests"] = int(self._state.get("requests", 0)) + 1
            self._save_locked()
            return True

    def reconcile(self, reserved_neurons: float, actual_neurons: float) -> None:
        with self._lock:
            if self.corrupted:
                return
            self._ensure_today_locked()
            delta = float(actual_neurons) - float(reserved_neurons)
            updated = max(0.0, float(self._state.get("estimated_neurons", 0.0)) + delta)
            self._state["estimated_neurons"] = round(updated, 4)
            self._save_locked()

    def trip_circuit_breaker(self) -> None:
        with self._lock:
            self.circuit_open = True


class SupabaseQuotaAdapter:
    """
    Shared multi-instance Cloudflare quota storage backed by Supabase PostgREST RPC
    (`reserve_cf_neurons` / `reconcile_cf_neurons` on `public.cloudflare_quota_usage`).
    Fails closed if Supabase is unreachable or returns an error.
    """

    def __init__(self, url: str, service_key: str, daily_budget: int = 4000) -> None:
        self.url = url.strip().rstrip("/")
        self.service_key = service_key.strip()
        self.daily_budget = max(0, int(daily_budget))
        self.circuit_open = False
        self.corrupted = False
        self._lock = threading.Lock()
        self._last_used = 0.0

    def _headers(self) -> dict[str, str]:
        return {
            "apikey": self.service_key,
            "Authorization": f"Bearer {self.service_key}",
            "Content-Type": "application/json",
        }

    def used_today(self) -> float:
        today = _utc_today()
        endpoint = f"{self.url}/rest/v1/cloudflare_quota_usage?utc_date=eq.{today}&select=estimated_neurons"
        try:
            r = requests.get(endpoint, headers=self._headers(), timeout=8)
            if r.status_code >= 400:
                return self._last_used
            rows = r.json()
            if rows:
                self._last_used = float(rows[0].get("estimated_neurons", 0.0))
            return self._last_used
        except (requests.RequestException, ValueError, TypeError):
            return self._last_used

    def remaining(self) -> float:
        if self.corrupted:
            return 0.0
        return max(0.0, self.daily_budget - self.used_today())

    def reserve(self, estimated_neurons: float) -> bool:
        with self._lock:
            if self.circuit_open or self.corrupted:
                return False
            endpoint = f"{self.url}/rest/v1/rpc/reserve_cf_neurons"
            payload = {
                "p_utc_date": _utc_today(),
                "p_amount": float(estimated_neurons),
                "p_daily_budget": float(self.daily_budget),
            }
            try:
                r = requests.post(endpoint, json=payload, headers=self._headers(), timeout=8)
                if r.status_code >= 400:
                    # Fail closed when shared quota RPC is unavailable
                    self.circuit_open = True
                    return False
                data = r.json()
                if isinstance(data, list) and data:
                    data = data[0]
                allowed = bool(data.get("allowed", False)) if isinstance(data, dict) else bool(data)
                if isinstance(data, dict) and "estimated_neurons" in data:
                    self._last_used = float(data["estimated_neurons"])
                if not allowed:
                    self.circuit_open = True
                return allowed
            except (requests.RequestException, ValueError, TypeError):
                self.circuit_open = True
                return False

    def reconcile(self, reserved_neurons: float, actual_neurons: float) -> None:
        delta = float(actual_neurons) - float(reserved_neurons)
        if abs(delta) < 1e-6:
            return
        endpoint = f"{self.url}/rest/v1/rpc/reconcile_cf_neurons"
        payload = {"p_utc_date": _utc_today(), "p_delta": delta}
        try:
            requests.post(endpoint, json=payload, headers=self._headers(), timeout=8)
        except requests.RequestException:
            pass

    def trip_circuit_breaker(self) -> None:
        with self._lock:
            self.circuit_open = True


def build_shared_quota_adapter(local_path: Path, daily_budget: int = 4000):
    """Select Supabase shared quota storage when configured, else local file adapter."""
    sb_url = os.getenv("SUPABASE_URL", "").strip()
    sb_key = (
        os.getenv("SUPABASE_SERVICE_ROLE_KEY", "").strip()
        or os.getenv("SUPABASE_SECRET_KEY", "").strip()
    )
    use_shared = os.getenv("USE_SHARED_QUOTA", "auto").strip().lower()
    if use_shared == "supabase" or (use_shared == "auto" and sb_url and sb_key):
        return SupabaseQuotaAdapter(sb_url, sb_key, daily_budget=daily_budget)
    return LocalFileQuotaAdapter(local_path, daily_budget=daily_budget)


class CheckpointStore:
    """Persists completed stage outputs per run_id for idempotent resume after failures."""

    def __init__(self, run_dir: Path) -> None:
        self.run_dir = Path(run_dir)
        self.run_dir.mkdir(parents=True, exist_ok=True)
        self.path = self.run_dir / "checkpoint.json"
        self._lock = threading.Lock()
        self._state = self._load()

    def _load(self) -> dict[str, Any]:
        if not self.path.is_file():
            return {"completed_stages": [], "stages": {}, "updated_at": _utc_now_iso()}
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                data.setdefault("completed_stages", [])
                data.setdefault("stages", {})
                return data
        except (ValueError, OSError):
            pass
        return {"completed_stages": [], "stages": {}, "updated_at": _utc_now_iso()}

    def _save_locked(self) -> None:
        self._state["updated_at"] = _utc_now_iso()
        tmp = self.path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(self._state, indent=2), encoding="utf-8")
        tmp.replace(self.path)

    def has_stage(self, stage_name: str) -> bool:
        with self._lock:
            return stage_name in self._state.get("completed_stages", [])

    def get_stage(self, stage_name: str, default: Any = None) -> Any:
        with self._lock:
            return self._state.get("stages", {}).get(stage_name, default)

    def save_stage(self, stage_name: str, data: Any, mark_completed: bool = True) -> None:
        with self._lock:
            self._state.setdefault("stages", {})[stage_name] = data
            completed = self._state.setdefault("completed_stages", [])
            if mark_completed and stage_name not in completed:
                completed.append(stage_name)
            self._save_locked()


class ProductMemoryStore:
    """
    Persistent product-scoped research memory across runs.
    Tracks seen post/comment IDs, unique authors, qualified/rejected/audited history,
    and confirmed real customer anchors with provenance.
    """

    def __init__(self, base_dir: Path, product_id: str) -> None:
        self.base_dir = Path(base_dir) / "_product_memory"
        self.base_dir.mkdir(parents=True, exist_ok=True)
        safe_id = "".join(c if c.isalnum() or c in ("-", "_") else "_" for c in product_id.lower())[:64] or "default"
        self.path = self.base_dir / f"{safe_id}.json"
        self._lock = threading.Lock()
        self._data = self._load()

    def _load(self) -> dict[str, Any]:
        if not self.path.is_file():
            return {
                "product_id": self.path.stem,
                "seen_post_ids": {},
                "seen_comment_ids": {},
                "authors": {},
                "prospects": {},
                "rejected_ids": {},
                "real_anchors": [],
                "last_discovery_at": None,
                "last_qualification_at": None,
            }
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                return raw
        except (ValueError, OSError):
            pass
        return {
            "product_id": self.path.stem,
            "seen_post_ids": {},
            "seen_comment_ids": {},
            "authors": {},
            "prospects": {},
            "rejected_ids": {},
            "real_anchors": [],
            "last_discovery_at": None,
            "last_qualification_at": None,
        }

    def _save_locked(self) -> None:
        tmp = self.path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(self._data, indent=2), encoding="utf-8")
        tmp.replace(self.path)

    def is_previously_known(self, candidate_id: str, reevaluate_after_days: int = 14) -> bool:
        with self._lock:
            rec = self._data.get("prospects", {}).get(candidate_id) or self._data.get("rejected_ids", {}).get(candidate_id)
            if not rec:
                return False
            last_ts = rec.get("last_evaluated_ts", 0)
            if reevaluate_after_days > 0 and (time.time() - last_ts) >= reevaluate_after_days * 86400:
                return False
            return True

    def record_discovery(self, candidates: list[dict[str, Any]]) -> dict[str, int]:
        now_iso = _utc_now_iso()
        now_ts = time.time()
        new_count, known_count = 0, 0
        with self._lock:
            for c in candidates:
                cid = str(c.get("id", ""))
                if not cid:
                    continue
                target_map = self._data["seen_comment_ids"] if c.get("candidate_type") == "comment" else self._data["seen_post_ids"]
                if cid in target_map:
                    known_count += 1
                    target_map[cid]["last_seen_at"] = now_iso
                else:
                    new_count += 1
                    target_map[cid] = {"first_seen_at": now_iso, "last_seen_at": now_iso, "ts": now_ts}
            self._data["last_discovery_at"] = now_iso
            self._save_locked()
        return {"new_candidates": new_count, "previously_seen": known_count}

    def record_qualification_outcomes(
        self, qualified: list[dict[str, Any]], rejected_ids: list[str]
    ) -> None:
        now_iso = _utc_now_iso()
        now_ts = time.time()
        with self._lock:
            for p in qualified:
                cid = str(p.get("id", ""))
                if not cid:
                    continue
                prev = self._data["prospects"].get(cid, {})
                history = prev.get("history", [])
                history.append({
                    "ts": now_iso,
                    "status": p.get("qualification_status", "qualified_verified"),
                    "intent_classification": p.get("intent_classification"),
                    "score": p.get("score"),
                })
                self._data["prospects"][cid] = {
                    "id": cid,
                    "author": p.get("author", ""),
                    "status": p.get("qualification_status", "qualified_verified"),
                    "last_evaluated_ts": now_ts,
                    "evidence": p.get("evidence", ""),
                    "history": history[-10:],
                }
                author = (p.get("author") or "").strip().lower()
                if author:
                    self._data["authors"][author] = {"last_seen_at": now_iso}
                # Only verified qualified prospects can become trusted real anchors
                if p.get("qualification_status") == "qualified_verified" and p.get("evidence"):
                    anchor_text = f"{p.get('title', '')} — {p.get('evidence', '')}".strip(" —")
                    existing_texts = {a.get("text") for a in self._data.get("real_anchors", [])}
                    if anchor_text and anchor_text not in existing_texts:
                        self._data.setdefault("real_anchors", []).append({
                            "text": anchor_text[:500],
                            "source_id": cid,
                            "url": p.get("url", ""),
                            "verified": True,
                            "added_at": now_iso,
                        })
                        self._data["real_anchors"] = self._data["real_anchors"][-25:]
            for rid in rejected_ids:
                self._data["rejected_ids"][str(rid)] = {"last_evaluated_ts": now_ts, "last_evaluated_at": now_iso}
            self._data["last_qualification_at"] = now_iso
            self._save_locked()

    def get_real_anchors(self) -> list[dict[str, Any]]:
        with self._lock:
            return list(self._data.get("real_anchors", []))


class ResponseCache:
    """Thread-safe TTL cache for embeddings, posts, comments, websites, rules, and qualified evaluations."""

    def __init__(self, cache_dir: Path) -> None:
        self.cache_dir = Path(cache_dir) / "_cache"
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._mem: dict[str, tuple[float, Any]] = {}

    @staticmethod
    def make_key(namespace: str, *parts: Any) -> str:
        raw = "|".join(str(p) for p in parts)
        digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]
        return f"{namespace}_{digest}"

    def get(self, key: str, ttl_seconds: int = 86400) -> Optional[Any]:
        now = time.time()
        with self._lock:
            if key in self._mem:
                ts, val = self._mem[key]
                if now - ts <= ttl_seconds:
                    return val
                del self._mem[key]
            fpath = self.cache_dir / f"{key}.json"
            if fpath.is_file():
                try:
                    payload = json.loads(fpath.read_text(encoding="utf-8"))
                    ts = float(payload.get("ts", 0))
                    if now - ts <= ttl_seconds:
                        self._mem[key] = (ts, payload.get("val"))
                        return payload.get("val")
                except (ValueError, OSError):
                    pass
        return None

    def set(self, key: str, value: Any) -> None:
        now = time.time()
        with self._lock:
            self._mem[key] = (now, value)
            fpath = self.cache_dir / f"{key}.json"
            try:
                tmp = fpath.with_suffix(".json.tmp")
                tmp.write_text(json.dumps({"ts": now, "val": value}), encoding="utf-8")
                tmp.replace(fpath)
            except (TypeError, OSError):
                pass
