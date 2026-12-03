"use client";

import React, { createContext, useContext, useEffect, useState } from "react";
import { BRAND_CONFIG } from "@/config/brand";
import { DEMO_RUNS } from "@/lib/api/mock-data";
import type { CreateResearchInput, ResearchRun, RunStatus } from "@/types/research";

interface DemoRunsContextValue {
  runs: ResearchRun[];
  hydrated: boolean;
  getRun: (runId: string) => ResearchRun | undefined;
  createDemoRun: (
    runId: string,
    input: CreateResearchInput,
    initialStatus?: RunStatus
  ) => ResearchRun;
  updateDemoRun: (runId: string, patch: Partial<ResearchRun>) => void;
}

const DemoRunsContext = createContext<DemoRunsContextValue | null>(null);
const STORAGE_KEY = "threadscout_demo_runs_v1";

export function DemoRunsProvider({ children }: { children: React.ReactNode }) {
  const [runs, setRuns] = useState<ResearchRun[]>(
    BRAND_CONFIG.isDemoMode ? DEMO_RUNS : []
  );
  const [hydrated, setHydrated] = useState(false);

  useEffect(() => {
    if (!BRAND_CONFIG.isDemoMode) {
      setHydrated(true);
      return;
    }

    try {
      const saved = window.sessionStorage.getItem(STORAGE_KEY);
      if (saved) {
        const parsed = JSON.parse(saved) as ResearchRun[];
        if (Array.isArray(parsed) && parsed.length > 0) {
          setRuns(parsed);
        }
      }
    } catch {
      // Ignore storage errors
    } finally {
      setHydrated(true);
    }
  }, []);

  const persist = (next: ResearchRun[]) => {
    setRuns(next);
    try {
      window.sessionStorage.setItem(STORAGE_KEY, JSON.stringify(next));
    } catch {
      // Ignore storage quota errors
    }
  };

  const getRun = (runId: string) => runs.find((r) => r.id === runId);

  const createDemoRun = (
    runId: string,
    input: CreateResearchInput,
    initialStatus: RunStatus = "waiting_for_payment"
  ): ResearchRun => {
    const now = new Date().toISOString();
    const newRun: ResearchRun = {
      id: runId,
      websiteUrl: input.websiteUrl,
      targetAudience: input.targetAudience,
      pricingTier: input.pricingTier,
      showcaseConsentGranted: input.showcaseConsentGranted,
      status: initialStatus,
      createdAt: now,
      updatedAt: now,
      isDemo: true,
      currentStageIndex: 0,
    };
    const next = [newRun, ...runs.filter((r) => r.id !== runId)];
    persist(next);
    return newRun;
  };

  const updateDemoRun = (runId: string, patch: Partial<ResearchRun>) => {
    const next = runs.map((r) =>
      r.id === runId
        ? { ...r, ...patch, updatedAt: new Date().toISOString() }
        : r
    );
    persist(next);
  };

  return (
    <DemoRunsContext.Provider
      value={{ runs, hydrated, getRun, createDemoRun, updateDemoRun }}
    >
      {children}
    </DemoRunsContext.Provider>
  );
}

export function useDemoRuns() {
  const ctx = useContext(DemoRunsContext);
  if (!ctx) {
    throw new Error("useDemoRuns must be used within DemoRunsProvider");
  }
  return ctx;
}
