from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import time
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware

from models import (
    CreateResearchInput,
    ResearchDeliverables,
    ResearchRun,
    ResearchStatusResponse,
)
from runner import AgentRunner
from store import RunStore, default_stages, utc_now_iso

load_dotenv()

DATA_DIR = Path(os.getenv("DATA_DIR", "./data")).resolve()
FRONTEND_ORIGIN = os.getenv("FRONTEND_ORIGIN", "http://localhost:3000")
REQUIRE_PAYMENT_CONFIRMATION = (
    os.getenv("REQUIRE_PAYMENT_CONFIRMATION", "false").strip().lower() == "true"
)
DODO_WEBHOOK_KEY = os.getenv("DODO_PAYMENTS_WEBHOOK_KEY", "").strip()

store = RunStore(DATA_DIR)
runner = AgentRunner(store, DATA_DIR)

app = FastAPI(
    title="findredditcustomers Research Backend",
    version="0.1.0",
    description="FastAPI wrapper around backend/agent.py for findredditcustomers.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[FRONTEND_ORIGIN],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _generate_run_id() -> str:
    return f"run-{int(time.time() * 1000):x}"


def _verify_dodo_signature(
    raw_body: bytes,
    webhook_id: str | None,
    webhook_timestamp: str | None,
    webhook_signature: str | None,
) -> bool:
    """Verify Standard Webhooks HMAC-SHA256 signature used by Dodo Payments."""
    if not DODO_WEBHOOK_KEY:
        return False
    if not (webhook_id and webhook_timestamp and webhook_signature):
        return False

    secret_part = (
        DODO_WEBHOOK_KEY.split("_", 1)[1]
        if DODO_WEBHOOK_KEY.startswith("whsec_")
        else DODO_WEBHOOK_KEY
    )
    try:
        secret_bytes = base64.b64decode(secret_part)
    except Exception:
        secret_bytes = DODO_WEBHOOK_KEY.encode("utf-8")

    signed_content = f"{webhook_id}.{webhook_timestamp}.{raw_body.decode('utf-8')}".encode(
        "utf-8"
    )
    expected = base64.b64encode(
        hmac.new(secret_bytes, signed_content, hashlib.sha256).digest()
    ).decode("utf-8")

    for sig in webhook_signature.split():
        candidate = sig.split(",", 1)[1] if "," in sig else sig
        if hmac.compare_digest(expected, candidate):
            return True
    return False


@app.get("/health")
def health():
    return {
        "ok": True,
        "requirePaymentConfirmation": REQUIRE_PAYMENT_CONFIRMATION,
        "dataDir": str(DATA_DIR),
    }


@app.get("/research/runs", response_model=list[ResearchRun])
def list_research_runs():
    return store.list_runs()


@app.post("/research/runs", response_model=ResearchRun)
def create_research_run(payload: CreateResearchInput):
    if payload.pricingTier == "showcase" and not payload.showcaseConsentGranted:
        raise HTTPException(
            status_code=400,
            detail="Explicit consent is required for the $2.49 showcase option.",
        )

    run_id = payload.runId or _generate_run_id()
    now = utc_now_iso()
    initial_status = (
        "waiting_for_payment" if REQUIRE_PAYMENT_CONFIRMATION else "queued"
    )

    run = ResearchRun(
        id=run_id,
        websiteUrl=payload.websiteUrl.strip(),
        targetAudience=payload.targetAudience.strip(),
        pricingTier=payload.pricingTier,
        showcaseConsentGranted=payload.showcaseConsentGranted,
        status=initial_status,
        createdAt=now,
        updatedAt=now,
        isDemo=False,
        currentStageIndex=0,
        stages=default_stages(),
        notes=payload.notes,
    )
    store.upsert_run(run)

    if not REQUIRE_PAYMENT_CONFIRMATION:
        runner.start_run(run_id)

    return store.get_run(run_id) or run


@app.get("/research/runs/{run_id}", response_model=ResearchRun)
def get_research_run(run_id: str):
    run = store.get_run(run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Research run not found.")
    return run


@app.get("/research/runs/{run_id}/status", response_model=ResearchStatusResponse)
def get_research_status(run_id: str):
    run = store.get_run(run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Research run not found.")
    return ResearchStatusResponse(
        id=run.id,
        status=run.status,
        stages=run.stages,
        errorMessage=run.errorMessage,
        updatedAt=run.updatedAt,
    )


@app.get("/research/runs/{run_id}/results", response_model=ResearchDeliverables)
def get_research_results(run_id: str):
    run = store.get_run(run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Research run not found.")

    run_dir = DATA_DIR / run_id
    csv_path = run_dir / "results.csv"
    md_path = run_dir / "results.md"
    log_path = run_dir / "log.md"
    live_log_path = run_dir / "live_stdout.log"

    results_csv = csv_path.read_text(encoding="utf-8") if csv_path.is_file() else None
    results_md = md_path.read_text(encoding="utf-8") if md_path.is_file() else None

    if log_path.is_file():
        log_md = log_path.read_text(encoding="utf-8")
    elif live_log_path.is_file():
        log_md = live_log_path.read_text(encoding="utf-8")
    else:
        log_md = None

    missing: list[Literal["results.csv", "results.md", "log.md"]] = []
    if results_csv is None:
        missing.append("results.csv")
    if results_md is None:
        missing.append("results.md")
    if log_md is None:
        missing.append("log.md")

    return ResearchDeliverables(
        runId=run_id,
        resultsCsv=results_csv,
        resultsMd=results_md,
        logMd=log_md,
        isDemo=False,
        missingFiles=missing,
    )


@app.post("/research/runs/{run_id}/confirm-payment", response_model=ResearchRun)
def confirm_payment(run_id: str):
    """Manual/local payment confirmation endpoint when REQUIRE_PAYMENT_CONFIRMATION=true."""
    run = store.get_run(run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Research run not found.")
    if run.status != "waiting_for_payment":
        return run
    updated = store.update_run(run_id, status="payment_confirmed")
    runner.start_run(run_id)
    return updated or run


@app.post("/webhooks/dodo")
async def dodo_webhook(
    request: Request,
    webhook_id: str | None = Header(default=None, alias="webhook-id"),
    webhook_timestamp: str | None = Header(default=None, alias="webhook-timestamp"),
    webhook_signature: str | None = Header(default=None, alias="webhook-signature"),
):
    raw_body = await request.body()
    if DODO_WEBHOOK_KEY and not _verify_dodo_signature(
        raw_body, webhook_id, webhook_timestamp, webhook_signature
    ):
        raise HTTPException(status_code=401, detail="Invalid Dodo webhook signature.")

    try:
        event = json.loads(raw_body.decode("utf-8"))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid JSON payload.") from exc

    event_type = event.get("type", "")
    data = event.get("data") or {}
    metadata = data.get("metadata") or {}
    run_id = metadata.get("run_id")

    if event_type == "payment.succeeded" and run_id:
        run = store.get_run(run_id)
        if run and run.status == "waiting_for_payment":
            store.update_run(run_id, status="payment_confirmed")
            runner.start_run(run_id)
    elif event_type in ("payment.failed", "payment.cancelled") and run_id:
        run = store.get_run(run_id)
        if run and run.status == "waiting_for_payment":
            store.update_run(
                run_id,
                status="failed",
                errorMessage=f"Payment reported as {event_type}.",
            )

    return {"received": True}
