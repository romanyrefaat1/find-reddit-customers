from __future__ import annotations

from typing import Literal, Optional
from pydantic import BaseModel, Field

PricingTier = Literal["private", "showcase"]

RunStatus = Literal[
    "waiting_for_payment",
    "payment_confirmed",
    "queued",
    "running",
    "generating_results",
    "completed",
    "failed",
]

StageStatus = Literal["pending", "active", "completed", "failed"]


class ExecutionStage(BaseModel):
    id: str
    label: str
    description: str
    status: StageStatus = "pending"


class CreateResearchInput(BaseModel):
    websiteUrl: str = Field(..., min_length=3)
    targetAudience: str = Field(..., min_length=5)
    pricingTier: PricingTier = "private"
    showcaseConsentGranted: bool = False
    notes: Optional[str] = None
    runId: Optional[str] = None


class ResearchRun(BaseModel):
    id: str
    websiteUrl: str
    targetAudience: str
    pricingTier: PricingTier
    showcaseConsentGranted: bool
    status: RunStatus
    createdAt: str
    updatedAt: str
    completedAt: Optional[str] = None
    prospectsCount: Optional[int] = None
    aTierCount: Optional[int] = None
    averageScore: Optional[float] = None
    errorMessage: Optional[str] = None
    isDemo: bool = False
    currentStageIndex: int = 0
    stages: Optional[list[ExecutionStage]] = None
    notes: Optional[str] = None


class ResearchStatusResponse(BaseModel):
    id: str
    status: RunStatus
    stages: Optional[list[ExecutionStage]] = None
    errorMessage: Optional[str] = None
    updatedAt: str


class ResearchDeliverables(BaseModel):
    runId: str
    resultsCsv: Optional[str] = None
    resultsMd: Optional[str] = None
    logMd: Optional[str] = None
    isDemo: bool = False
    missingFiles: list[Literal["results.csv", "results.md", "log.md"]] = Field(
        default_factory=list
    )
