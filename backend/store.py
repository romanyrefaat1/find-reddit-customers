from __future__ import annotations

import json
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from models import ExecutionStage, ResearchRun
from supabase_sync import SupabaseSync


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def default_stages() -> list[ExecutionStage]:
    return [
        ExecutionStage(
            id="understand_website",
            label="Understanding the website",
            description="Analyzing product positioning, features, and value proposition.",
            status="pending",
        ),
        ExecutionStage(
            id="identify_audience",
            label="Identifying the target audience",
            description="Extracting buyer pain points and high-intent search queries.",
            status="pending",
        ),
        ExecutionStage(
            id="discover_conversations",
            label="Discovering relevant Reddit conversations",
            description="Searching relevant subreddits for active problem discussions.",
            status="pending",
        ),
        ExecutionStage(
            id="evaluate_opportunities",
            label="Evaluating candidate opportunities",
            description="Reviewing excerpts, intent signals, and validation flags.",
            status="pending",
        ),
        ExecutionStage(
            id="rank_prospects",
            label="Ranking potential customers",
            description="Applying semantic similarity and buyer scoring.",
            status="pending",
        ),
        ExecutionStage(
            id="prepare_deliverables",
            label="Preparing the final deliverables",
            description="Compiling results.csv, results.md, and log.md.",
            status="pending",
        ),
    ]


class RunStore:
    """Thread-safe JSON file store + optional Supabase Realtime sync."""

    def __init__(self, data_dir: Path) -> None:
        self.data_dir = data_dir
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.index_path = self.data_dir / "runs_index.json"
        self._lock = threading.Lock()
        self._runs: dict[str, ResearchRun] = {}
        self.supabase = SupabaseSync()
        self._load()

    def _load(self) -> None:
        if not self.index_path.is_file():
            return
        try:
            raw = json.loads(self.index_path.read_text(encoding="utf-8"))
            if isinstance(raw, list):
                for item in raw:
                    run = ResearchRun.model_validate(item)
                    self._runs[run.id] = run
        except (ValueError, OSError):
            pass

    def _save_locked(self) -> None:
        ordered = sorted(
            self._runs.values(),
            key=lambda r: r.createdAt,
            reverse=True,
        )
        payload = [r.model_dump() for r in ordered]
        tmp_path = self.index_path.with_suffix(".json.tmp")
        tmp_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        tmp_path.replace(self.index_path)

    def list_runs(self) -> list[ResearchRun]:
        with self._lock:
            return sorted(
                self._runs.values(),
                key=lambda r: r.createdAt,
                reverse=True,
            )

    def get_run(self, run_id: str) -> Optional[ResearchRun]:
        with self._lock:
            return self._runs.get(run_id)

    def upsert_run(self, run: ResearchRun) -> ResearchRun:
        with self._lock:
            self._runs[run.id] = run
            self._save_locked()
        self.supabase.sync_run(run)
        return run

    def update_run(
        self,
        run_id: str,
        results_csv: Optional[str] = None,
        results_md: Optional[str] = None,
        log_md: Optional[str] = None,
        **fields,
    ) -> Optional[ResearchRun]:
        with self._lock:
            existing = self._runs.get(run_id)
            if not existing:
                return None
            updated = existing.model_copy(
                update={**fields, "updatedAt": utc_now_iso()}
            )
            self._runs[run_id] = updated
            self._save_locked()
        self.supabase.sync_run(
            updated,
            results_csv=results_csv,
            results_md=results_md,
            log_md=log_md,
        )
        return updated

    def set_stage(self, run_id: str, stage_index: int) -> Optional[ResearchRun]:
        with self._lock:
            existing = self._runs.get(run_id)
            if not existing:
                return None
            stages = existing.stages or default_stages()
            new_stages: list[ExecutionStage] = []
            for idx, st in enumerate(stages):
                if idx < stage_index:
                    new_stages.append(st.model_copy(update={"status": "completed"}))
                elif idx == stage_index:
                    new_stages.append(st.model_copy(update={"status": "active"}))
                else:
                    new_stages.append(st.model_copy(update={"status": "pending"}))
            updated = existing.model_copy(
                update={
                    "currentStageIndex": stage_index,
                    "stages": new_stages,
                    "updatedAt": utc_now_iso(),
                }
            )
            self._runs[run_id] = updated
            self._save_locked()
        self.supabase.sync_run(updated)
        return updated
