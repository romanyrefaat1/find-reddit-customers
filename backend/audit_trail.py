from __future__ import annotations

import csv
import json
import re
import threading
import traceback
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

SECRET_KEY_RE = re.compile(r"(api[_-]?key|token|secret|password|authorization|bearer)", re.I)
BEARER_VALUE_RE = re.compile(r"(Bearer\s+)[A-Za-z0-9\-._~+/]+=*", re.I)
QUERY_KEY_RE = re.compile(r"([?&](?:key|api_key|token|access_token)=)[^&\s]+", re.I)
GOOGLE_KEY_RE = re.compile(r"AIza[0-9A-Za-z\-_]{20,}")


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def redact_secrets(obj: Any) -> Any:
    """Recursively redact credentials, tokens, and authorization headers before logging."""
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            if SECRET_KEY_RE.search(str(k)):
                out[k] = "[REDACTED]"
            else:
                out[k] = redact_secrets(v)
        return out
    if isinstance(obj, list):
        return [redact_secrets(x) for x in obj]
    if isinstance(obj, str):
        s = BEARER_VALUE_RE.sub(r"\1[REDACTED]", obj)
        s = QUERY_KEY_RE.sub(r"\1[REDACTED]", s)
        s = GOOGLE_KEY_RE.sub("[REDACTED_KEY]", s)
        return s
    return obj


class RunAuditTrail:
    """
    Incremental, thread-safe per-run audit trail under runs/run-{run_id}/
    covering planning, retrieval, processing, embeddings, qualification, ranking, exports, and logs.
    """

    SUBDIRS = (
        "planning",
        "retrieval",
        "retrieval/provider_responses",
        "processing",
        "embeddings",
        "qualification",
        "ranking",
        "exports",
        "logs",
    )

    def __init__(self, runs_root: Path | str, run_id: str, url: str = "", audience: str = "", all_log_mirror: Optional[Path | str] = None, exact_run_dir: Optional[Path | str] = None) -> None:
        clean_id = run_id if str(run_id).startswith("run-") else f"run-{run_id}"
        self.run_id = clean_id
        self.run_dir = Path(exact_run_dir) if exact_run_dir else (Path(runs_root) / clean_id)
        self._lock = threading.Lock()
        self.started_at = utc_now_iso()
        self.url = url
        self.audience = audience
        self.journeys: dict[str, dict[str, Any]] = {}
        self.artifact_errors: list[str] = []

        self.run_dir.mkdir(parents=True, exist_ok=True)
        self.all_log_path = self.run_dir / "logs" / "all.log"
        self.all_log_mirror = Path(all_log_mirror) if all_log_mirror else None
        if self.all_log_mirror:
            self.all_log_mirror.parent.mkdir(parents=True, exist_ok=True)
        for sub in self.SUBDIRS:
            (self.run_dir / sub).mkdir(parents=True, exist_ok=True)

        self.write_json(
            "manifest.json",
            {
                "run_id": self.run_id,
                "url": url,
                "audience": audience,
                "started_at": self.started_at,
                "status": "running",
                "run_dir": str(self.run_dir),
            },
        )
        self.log_event("run_started", {"url": url})

    def _path(self, rel_path: str) -> Path:
        return self.run_dir / rel_path

    def write_json(self, rel_path: str, data: Any) -> None:
        target = self._path(rel_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        safe = redact_secrets(data)
        with self._lock:
            try:
                target.write_text(json.dumps(safe, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
            except Exception as exc:
                self.artifact_errors.append(f"write_json({rel_path}): {exc}")

    def append_jsonl(self, rel_path: str, record: Any) -> None:
        target = self._path(rel_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        safe = redact_secrets(record)
        line = json.dumps(safe, ensure_ascii=False, default=str) + "\n"
        with self._lock:
            try:
                with target.open("a", encoding="utf-8") as f:
                    f.write(line)
                    f.flush()
            except Exception as exc:
                self.artifact_errors.append(f"append_jsonl({rel_path}): {exc}")

    def append_jsonl_many(self, rel_path: str, records: list[Any]) -> None:
        if not records:
            return
        if rel_path in ("retrieval/raw_posts.jsonl", "retrieval/raw_comments.jsonl", "ranking/extracted_signals.jsonl", "ranking/final_rankings.jsonl"):
            for r in records:
                self.append_all_log(rel_path, r)
        target = self._path(rel_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        lines = [json.dumps(redact_secrets(r), ensure_ascii=False, default=str) + "\n" for r in records]
        with self._lock:
            try:
                with target.open("a", encoding="utf-8") as f:
                    f.writelines(lines)
                    f.flush()
            except Exception as exc:
                self.artifact_errors.append(f"append_jsonl_many({rel_path}): {exc}")

    def write_csv(self, rel_path: str, rows: list[dict[str, Any]], fieldnames: Optional[list[str]] = None) -> None:
        target = self._path(rel_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        safe_rows = [redact_secrets(r) for r in rows]
        if fieldnames is None:
            keys: list[str] = []
            seen: set[str] = set()
            for r in safe_rows:
                for k in r.keys():
                    if k not in seen:
                        seen.add(k)
                        keys.append(k)
            fieldnames = keys or ["empty"]
        with self._lock:
            try:
                with target.open("w", newline="", encoding="utf-8") as f:
                    writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
                    writer.writeheader()
                    if safe_rows:
                        writer.writerows(safe_rows)
                    f.flush()
            except Exception as exc:
                self.artifact_errors.append(f"write_csv({rel_path}): {exc}")


    def append_all_log(self, category: str, data: Any) -> None:
        safe = redact_secrets(data)
        entry = json.dumps({"timestamp": utc_now_iso(), "category": category, "data": safe}, ensure_ascii=False, default=str) + "\n"
        with self._lock:
            for target in ([self.all_log_path] + ([self.all_log_mirror] if self.all_log_mirror else [])):
                try:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    with target.open("a", encoding="utf-8") as f:
                        f.write(entry)
                        f.flush()
                except Exception as exc:
                    self.artifact_errors.append(f"append_all_log({target}): {exc}")

    def log_line(self, message: str) -> None:
        target = self._path("logs/execution.log")
        safe_msg = redact_secrets(str(message))
        line = f"[{utc_now_iso()}] {safe_msg}\n"
        with self._lock:
            try:
                with target.open("a", encoding="utf-8") as f:
                    f.write(line)
                    f.flush()
            except Exception as exc:
                self.artifact_errors.append(f"log_line: {exc}")

    def log_event(self, event_type: str, payload: Optional[dict[str, Any]] = None) -> None:
        self.append_all_log(f"event:{event_type}", payload or {})
        self.append_jsonl(
            "logs/events.jsonl",
            {
                "timestamp": utc_now_iso(),
                "run_id": self.run_id,
                "event_type": event_type,
                "payload": payload or {},
            },
        )
        self.log_line(f"{event_type}: {json.dumps(redact_secrets(payload or {}), ensure_ascii=False, default=str)}")

    def log_error(self, stage: str, message: str, exc: Optional[BaseException] = None, context: Optional[dict[str, Any]] = None) -> None:
        rec = {
            "timestamp": utc_now_iso(),
            "run_id": self.run_id,
            "stage": stage,
            "message": str(message),
            "context": context or {},
            "traceback": traceback.format_exc() if exc is not None else "",
        }
        self.append_jsonl("logs/errors.jsonl", rec)
        self.append_all_log(f"error:{stage}", rec)
        self.log_line(f"ERROR [{stage}] {message}")

    def log_model_usage(
        self,
        *,
        stage: str,
        provider: str,
        model: str,
        prompt_version: str = "v2",
        record_id: str = "",
        prompt_preview: str = "",
        raw_response: Any = None,
        parsed_ok: bool = True,
        parse_error: str = "",
        retry_attempt: int = 0,
        input_tokens: int = 0,
        output_tokens: int = 0,
        estimated_neurons: float = 0.0,
        outcome: str = "ok",
    ) -> None:
        self.append_all_log(f"llm:{stage}:{provider}:{model}", {"record_id": record_id, "prompt_preview": prompt_preview[:600], "raw_response": raw_response, "parsed_ok": parsed_ok, "parse_error": parse_error, "outcome": outcome})
        self.append_jsonl(
            "logs/model_usage.jsonl",
            {
                "timestamp": utc_now_iso(),
                "stage": stage,
                "provider": provider,
                "model": model,
                "prompt_version": prompt_version,
                "record_id": record_id,
                "prompt_preview": prompt_preview[:600],
                "raw_response": raw_response if isinstance(raw_response, (dict, list)) else str(raw_response)[:800],
                "parsed_ok": parsed_ok,
                "parse_error": parse_error,
                "retry_attempt": retry_attempt,
                "input_tokens": input_tokens,
                "output_tokens": output_tokens,
                "estimated_neurons": estimated_neurons,
                "outcome": outcome,
            },
        )

    def save_provider_response(self, filename: str, payload: Any) -> str:
        safe_name = re.sub(r"[^a-zA-Z0-9._-]+", "_", filename)[:120]
        rel = f"retrieval/provider_responses/{safe_name}.json"
        self.write_json(rel, payload)
        return rel

    def log_provider_activity(self, entry: dict[str, Any]) -> None:
        rec = {"timestamp": utc_now_iso(), **entry}
        self.append_jsonl("retrieval/provider_activity.jsonl", rec)
        self.append_all_log("provider_activity", rec)

    def update_journey(
        self,
        record_id: str,
        source_type: str = "post",
        stage_updates: Optional[dict[str, bool]] = None,
        rejection_reason: Optional[str] = None,
        priority_tier: Optional[str] = None,
    ) -> None:
        with self._lock:
            j = self.journeys.setdefault(
                record_id,
                {
                    "record_id": record_id,
                    "source_type": source_type,
                    "stages": {
                        "fetched": False,
                        "normalized": False,
                        "deduplicated": False,
                        "embedded": False,
                        "pass1_evaluated": False,
                        "pass1_accepted": False,
                        "pass2_evaluated": False,
                        "pass2_accepted": False,
                        "final_lead": False,
                    },
                    "rejection_reason": None,
                    "priority_tier": None,
                },
            )
            if stage_updates:
                j["stages"].update(stage_updates)
            if rejection_reason is not None:
                j["rejection_reason"] = rejection_reason
            if priority_tier is not None:
                j["priority_tier"] = priority_tier

    def flush_journeys(self) -> None:
        with self._lock:
            rows = list(self.journeys.values())
        target = self._path("processing/filtering_decisions.jsonl")
        target.parent.mkdir(parents=True, exist_ok=True)
        with self._lock:
            with target.open("w", encoding="utf-8") as f:
                for r in rows:
                    f.write(json.dumps(redact_secrets(r), ensure_ascii=False, default=str) + "\n")
                f.flush()

    def finalize(
        self,
        *,
        status: str,
        product_name: str,
        search_queries: list[str],
        subreddits: list[str],
        provider_counts: dict[str, int],
        funnel: dict[str, Any],
        embedding_counts: dict[str, int],
        tier_counts: dict[str, int],
        errors: list[str],
        telemetry_summary: dict[str, Any],
    ) -> Path:
        finished_at = utc_now_iso()
        self.flush_journeys()
        self.write_json(
            "manifest.json",
            {
                "run_id": self.run_id,
                "url": self.url,
                "product": product_name,
                "started_at": self.started_at,
                "finished_at": finished_at,
                "status": status,
                "funnel": funnel,
                "tier_counts": tier_counts,
                "telemetry": telemetry_summary,
                "artifact_errors": self.artifact_errors,
            },
        )

        lines = [
            f"# Run Summary — {self.run_id}",
            "",
            f"- **Status:** `{status}`",
            f"- **Started:** {self.started_at}",
            f"- **Finished:** {finished_at}",
            f"- **Product:** {product_name} ({self.url})",
            f"- **Subreddits Searched ({len(subreddits)}):** {', '.join('r/' + s for s in subreddits) or 'none'}",
            f"- **Search Queries ({len(search_queries)}):** {'; '.join(search_queries) or 'none'}",
            f"- **Providers Used:** {json.dumps(provider_counts)}",
            "",
            "## Stage-by-Stage Funnel",
            f"1. **Total Posts Fetched:** {funnel.get('posts_fetched', 0)}",
            f"2. **Total Comments Fetched:** {funnel.get('comments_fetched', 0)}",
            f"3. **Total Unique Records:** {funnel.get('unique_records', 0)} (Duplicates removed: {funnel.get('duplicates', 0)})",
            f"4. **Filtered Out (Sensitive / Invalid / Own-host):** {funnel.get('filtered_out', 0)}",
            f"5. **Eligible Candidates:** {funnel.get('eligible_candidates', 0)}",
            f"6. **Embedded (by model):** {json.dumps(embedding_counts)}",
            f"7. **Pass 1:** {funnel.get('pass1_evaluated', 0)} evaluated -> {funnel.get('pass1_accepted', 0)} accepted / {funnel.get('pass1_rejected', 0)} rejected",
            f"8. **Pass 2:** {funnel.get('pass2_evaluated', 0)} evaluated -> {funnel.get('pass2_accepted', 0)} accepted / {funnel.get('pass2_rejected', 0)} rejected",
            f"9. **Final Priority Tiers:** P1={tier_counts.get('P1', 0)}, P2={tier_counts.get('P2', 0)}, P3={tier_counts.get('P3', 0)}",
            "",
            "## Telemetry & Costs",
            f"- **Gemini Requests:** {telemetry_summary.get('gemini_requests', 0)} | **Cloudflare Requests:** {telemetry_summary.get('cloudflare_requests', 0)}",
            f"- **Tokens (in/out):** {telemetry_summary.get('total_input_tokens', 0)} / {telemetry_summary.get('total_output_tokens', 0)}",
            f"- **Estimated CF Neurons:** {telemetry_summary.get('estimated_cloudflare_neurons', 0.0)}",
            "",
            "## Errors & Provider Failures",
        ]
        if errors:
            for e in errors:
                lines.append(f"- {redact_secrets(e)}")
        else:
            lines.append("- None")

        lines.extend([
            "",
            "## Output Locations",
            f"- Run Directory: `{self.run_dir}`",
            f"- Final Leads CSV: `{self.run_dir / 'exports/final_leads.csv'}`",
            f"- Final Leads JSON: `{self.run_dir / 'exports/final_leads.json'}`",
            f"- All Evaluations CSV: `{self.run_dir / 'exports/all_evaluations.csv'}`",
            f"- Rejected Records CSV: `{self.run_dir / 'exports/rejected_records.csv'}`",
        ])

        summary_path = self._path("summary.md")
        summary_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        self.log_event("run_finished", {"status": status, "tiers": tier_counts})
        return summary_path
