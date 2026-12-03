from __future__ import annotations

import os
from typing import Optional

import requests

from models import ResearchRun


class SupabaseSync:
    """Pushes run state and deliverables to Supabase PostgREST so Supabase Realtime fires."""

    def __init__(self) -> None:
        self.url = os.getenv("SUPABASE_URL", "").strip().rstrip("/")
        self.service_key = (
            os.getenv("SUPABASE_SERVICE_ROLE_KEY", "").strip()
            or os.getenv("SUPABASE_SECRET_KEY", "").strip()
        )
        self.enabled = bool(self.url and self.service_key)
        if self.enabled:
            print(f"[supabase] Realtime sync enabled for {self.url}")
        else:
            print("[supabase] Sync disabled (SUPABASE_URL or SUPABASE_SERVICE_ROLE_KEY not set)")

    def sync_run(
        self,
        run: ResearchRun,
        results_csv: Optional[str] = None,
        results_md: Optional[str] = None,
        log_md: Optional[str] = None,
    ) -> None:
        if not self.enabled:
            return

        payload: dict = {
            "id": run.id,
            "website_url": run.websiteUrl,
            "target_audience": run.targetAudience,
            "pricing_tier": run.pricingTier,
            "showcase_consent_granted": run.showcaseConsentGranted,
            "status": run.status,
            "current_stage_index": run.currentStageIndex,
            "stages": [s.model_dump() for s in (run.stages or [])],
            "prospects_count": run.prospectsCount,
            "a_tier_count": run.aTierCount,
            "average_score": run.averageScore,
            "error_message": run.errorMessage,
            "notes": run.notes,
            "created_at": run.createdAt,
            "updated_at": run.updatedAt,
            "completed_at": run.completedAt,
        }
        if results_csv is not None:
            payload["results_csv"] = results_csv
        if results_md is not None:
            payload["results_md"] = results_md
        if log_md is not None:
            payload["log_md"] = log_md

        endpoint = f"{self.url}/rest/v1/research_runs?on_conflict=id"
        headers = {
            "apikey": self.service_key,
            "Authorization": f"Bearer {self.service_key}",
            "Content-Type": "application/json",
            "Prefer": "resolution=merge-duplicates,return=minimal",
        }
        try:
            resp = requests.post(endpoint, json=payload, headers=headers, timeout=10)
            if resp.status_code >= 400:
                print(
                    f"[supabase] Sync failed ({resp.status_code}) for {run.id}: {resp.text[:250]}",
                    flush=True,
                )
        except requests.RequestException as exc:
            print(f"[supabase] Network error syncing {run.id}: {exc}", flush=True)
