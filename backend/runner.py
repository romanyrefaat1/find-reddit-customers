from __future__ import annotations

import csv
import io
import re
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Optional

from models import ExecutionStage
from store import RunStore, default_stages, utc_now_iso

AGENT_PATH = Path(__file__).resolve().parent / "agent.py"
LIVE_LOG_SYNC_INTERVAL_SEC = 2.0


def _format_live_log(lines: list[str]) -> Optional[str]:
    if not lines:
        return None
    body = "".join(lines).rstrip()
    if not body:
        return None
    return f"### Live agent output\n\n```text\n{body}\n```"


def _extract_subreddits_from_notes(notes: Optional[str]) -> list[str]:
    if not notes:
        return []
    found = re.findall(r"(?i)\br/([A-Za-z0-9_]+)", notes)
    return list(dict.fromkeys(found))


def _summarize_csv(csv_text: str) -> tuple[int, int, Optional[float]]:
    if not csv_text.strip():
        return 0, 0, None
    reader = csv.DictReader(io.StringIO(csv_text))
    total = 0
    a_tier = 0
    scores: list[float] = []
    for row in reader:
        total += 1
        tier = (row.get("tier") or "").strip().upper()
        lead_tier = (row.get("lead_tier") or "").strip().lower()
        raw_score = (row.get("score") or "").strip()
        score_val: Optional[float] = None
        if raw_score:
            try:
                score_val = float(raw_score)
                scores.append(score_val)
            except ValueError:
                pass
        if tier == "A" or lead_tier == "high" or (score_val is not None and score_val >= 9):
            a_tier += 1
    avg = round(sum(scores) / len(scores), 2) if scores else None
    return total, a_tier, avg


class AgentRunner:
    """Runs backend/agent.py in an isolated subprocess per research run."""

    def __init__(self, store: RunStore, data_dir: Path) -> None:
        self.store = store
        self.data_dir = data_dir

    def start_run(self, run_id: str) -> None:
        thread = threading.Thread(
            target=self._execute, args=(run_id,), daemon=True, name=f"agent-{run_id}"
        )
        thread.start()

    def _execute(self, run_id: str) -> None:
        run = self.store.get_run(run_id)
        if not run:
            return

        run_dir = self.data_dir / run_id
        run_dir.mkdir(parents=True, exist_ok=True)
        stdout_log_path = run_dir / "live_stdout.log"

        self.store.update_run(run_id, status="queued", errorMessage=None)
        self.store.set_stage(run_id, 0)
        self.store.update_run(run_id, status="running")

        prompt_text = f"{run.websiteUrl} {run.targetAudience}".strip()
        cmd = [
            sys.executable,
            "-u",
            str(AGENT_PATH),
            "--yes",
            "--name",
            run_id,
            "--data-dir",
            str(self.data_dir),
        ]
        extra_subs = _extract_subreddits_from_notes(run.notes)
        if extra_subs:
            cmd.extend(["--subs", ",".join(extra_subs)])
        cmd.append(prompt_text)

        last_non_empty = ""
        live_lines: list[str] = []
        last_log_sync = 0.0

        try:
            proc = subprocess.Popen(
                cmd,
                cwd=str(AGENT_PATH.parent),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
            )

            with stdout_log_path.open("w", encoding="utf-8") as lf:
                assert proc.stdout is not None
                for raw_line in proc.stdout:
                    lf.write(raw_line)
                    lf.flush()
                    live_lines.append(raw_line)
                    line = raw_line.strip()
                    if not line:
                        continue
                    last_non_empty = line

                    stage_changed = False
                    if line.startswith("Reading "):
                        self.store.set_stage(run_id, 0)
                        stage_changed = True
                    elif "Building & sharpening search plan" in line:
                        self.store.set_stage(run_id, 1)
                        stage_changed = True
                    elif "Checking & discovering active subreddits" in line:
                        self.store.set_stage(run_id, 2)
                        stage_changed = True
                    elif (
                        line.startswith("Embedding ")
                        or line.startswith("Batch-triaging ")
                        or line.startswith("Pass 1")
                    ):
                        self.store.set_stage(run_id, 3)
                        stage_changed = True
                    elif line.startswith("Pass 2"):
                        self.store.set_stage(run_id, 4)
                        stage_changed = True
                    elif line.startswith("Saved "):
                        self.store.set_stage(run_id, 5)
                        self.store.update_run(
                            run_id,
                            status="generating_results",
                            log_md=_format_live_log(live_lines),
                        )
                        last_log_sync = time.monotonic()
                        continue

                    now_mono = time.monotonic()
                    if stage_changed or (now_mono - last_log_sync >= LIVE_LOG_SYNC_INTERVAL_SEC):
                        live_log_path = run_dir / "log.md"
                        current_log_md = (
                            live_log_path.read_text(encoding="utf-8")
                            if live_log_path.is_file()
                            else _format_live_log(live_lines)
                        )
                        self.store.update_run(
                            run_id,
                            log_md=current_log_md,
                        )
                        last_log_sync = now_mono

            return_code = proc.wait()
            if return_code != 0:
                self._mark_failed(
                    run_id,
                    last_non_empty
                    or f"Agent process exited with status code {return_code}.",
                    log_md=_format_live_log(live_lines),
                )
                return

            csv_path = run_dir / "results.csv"
            md_path = run_dir / "results.md"
            log_path = run_dir / "log.md"

            results_csv = csv_path.read_text(encoding="utf-8") if csv_path.is_file() else None
            results_md = md_path.read_text(encoding="utf-8") if md_path.is_file() else None
            log_md = (
                log_path.read_text(encoding="utf-8")
                if log_path.is_file()
                else _format_live_log(live_lines)
            )

            prospects_count = 0
            a_tier_count = 0
            avg_score: Optional[float] = None
            if results_csv:
                prospects_count, a_tier_count, avg_score = _summarize_csv(results_csv)

            completed_stages = [
                st.model_copy(update={"status": "completed"})
                for st in default_stages()
            ]
            self.store.update_run(
                run_id,
                results_csv=results_csv,
                results_md=results_md,
                log_md=log_md,
                status="completed",
                currentStageIndex=len(completed_stages),
                stages=completed_stages,
                completedAt=utc_now_iso(),
                prospectsCount=prospects_count,
                aTierCount=a_tier_count,
                averageScore=avg_score,
            )
        except Exception as exc:
            self._mark_failed(
                run_id,
                f"Backend runner error: {exc}",
                log_md=_format_live_log(live_lines),
            )

    def _mark_failed(
        self,
        run_id: str,
        message: str,
        log_md: Optional[str] = None,
    ) -> None:
        run = self.store.get_run(run_id)
        if not run:
            return
        stages = run.stages or default_stages()
        idx = min(run.currentStageIndex, len(stages) - 1)
        failed_stages: list[ExecutionStage] = []
        for i, st in enumerate(stages):
            if i < idx:
                failed_stages.append(st.model_copy(update={"status": "completed"}))
            elif i == idx:
                failed_stages.append(st.model_copy(update={"status": "failed"}))
            else:
                failed_stages.append(st.model_copy(update={"status": "pending"}))
        self.store.update_run(
            run_id,
            log_md=log_md,
            status="failed",
            stages=failed_stages,
            errorMessage=message,
        )
