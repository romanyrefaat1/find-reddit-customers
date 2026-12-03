import Papa from "papaparse";
import type { CsvParseSummary, ProspectRecord } from "@/types/prospect";

function parseOptionalNumber(val: string | undefined): number | null {
  if (val === undefined || val === null) return null;
  const trimmed = val.trim();
  if (!trimmed) return null;
  const num = Number(trimmed);
  return Number.isFinite(num) ? num : null;
}

function parseReviewFlags(
  rawFlags: string | undefined,
  duplicateFlag: string | null,
  validationStatus: string | null,
  authorPostCount: number | null
): string[] {
  const flags: string[] = [];
  if (
    duplicateFlag &&
    duplicateFlag.trim() &&
    duplicateFlag.trim().toLowerCase() !== "false" &&
    duplicateFlag.trim().toLowerCase() !== "no" &&
    duplicateFlag.trim() !== "0"
  ) {
    flags.push(
      duplicateFlag.trim().toLowerCase() === "true"
        ? "Same author has another overlapping discussion"
        : duplicateFlag.trim()
    );
  } else if (authorPostCount !== null && authorPostCount > 1) {
    flags.push(`Author appears in ${authorPostCount} qualified discussions`);
  }

  if (rawFlags && rawFlags.trim()) {
    const parts = rawFlags
      .split(/[;|,]/)
      .map((s) => s.trim())
      .filter(Boolean);
    for (const part of parts) {
      if (!flags.includes(part)) {
        flags.push(part);
      }
    }
  }

  if (validationStatus) {
    const normalized = validationStatus.trim().toLowerCase();
    if (
      normalized === "unverified" ||
      normalized === "needs_review" ||
      normalized === "not_verified" ||
      normalized === "unconfirmed"
    ) {
      flags.push("Source not independently verified");
    }
  }

  return flags;
}

function normalizeTier(
  rawTier: string | undefined,
  rawLeadTier?: string | undefined
): string | null {
  const candidate = (rawTier || "").trim().toUpperCase();
  if (candidate) {
    if (["A", "B", "C", "D"].includes(candidate)) return candidate;
    if (candidate.startsWith("A")) return "A";
    if (candidate.startsWith("B")) return "B";
    if (candidate.startsWith("C")) return "C";
    if (candidate.startsWith("D")) return "D";
    return candidate;
  }

  const lt = (rawLeadTier || "").trim().toLowerCase();
  if (lt === "high") return "A";
  if (lt === "medium") return "B";
  if (lt === "low") return "C";
  return null;
}

function normalizeIntent(rawIntent: string | undefined): string {
  const trimmed = (rawIntent || "").trim();
  if (!trimmed) return "Unspecified";
  if (trimmed.includes("_")) {
    const spaced = trimmed.replace(/_/g, " ");
    return spaced.charAt(0).toUpperCase() + spaced.slice(1);
  }
  return trimmed;
}

function parseListField(val: string | undefined): string[] {
  if (!val || !val.trim()) return [];
  return val
    .split(/[;,]/)
    .map((s) => s.trim())
    .filter(Boolean);
}

/**
 * Parses results.csv using Papa Parse.
 * Supports both v8.0 5-dimension scoring columns and legacy 4-factor columns.
 */
export function parseProspectsCsv(
  csvText: string | null | undefined
): CsvParseSummary {
  if (!csvText || !csvText.trim()) {
    return {
      prospects: [],
      totalRows: 0,
      skippedRows: 0,
      warnings: [],
      columnsFound: [],
    };
  }

  const parsed = Papa.parse<Record<string, string>>(csvText, {
    header: true,
    skipEmptyLines: "greedy",
    transformHeader: (header) => header.trim(),
  });

  const warnings: string[] = [];
  if (parsed.errors && parsed.errors.length > 0) {
    for (const err of parsed.errors.slice(0, 5)) {
      warnings.push(`Row ${err.row ?? "?"}: ${err.message}`);
    }
  }

  const columnsFound = parsed.meta.fields ?? [];
  const prospects: ProspectRecord[] = [];
  let skippedRows = 0;

  for (let i = 0; i < parsed.data.length; i++) {
    const row = parsed.data[i];
    if (!row || Object.values(row).every((v) => !v || !v.trim())) {
      skippedRows++;
      continue;
    }

    const score = parseOptionalNumber(row.score);
    const ppfScore = parseOptionalNumber(row.problem_product_fit_score);
    const ppfWeight = parseOptionalNumber(row.problem_product_fit_weight);
    const ppfContrib = parseOptionalNumber(row.problem_product_fit_contribution);

    const spiScore = parseOptionalNumber(row.switching_purchase_intent_score);
    const spiWeight = parseOptionalNumber(row.switching_purchase_intent_weight);
    const spiContrib = parseOptionalNumber(
      row.switching_purchase_intent_contribution
    );

    const recScore = parseOptionalNumber(row.recency_score);
    const recWeight = parseOptionalNumber(row.recency_weight);
    const recContrib = parseOptionalNumber(row.recency_contribution);

    const eqScore = parseOptionalNumber(row.evidence_quality_score);
    const eqWeight = parseOptionalNumber(row.evidence_quality_weight);
    const eqContrib = parseOptionalNumber(row.evidence_quality_contribution);

    // v8.0 5-dimension fields
    const buyerFit = parseOptionalNumber(row.buyer_fit);
    const problemRelevance = parseOptionalNumber(row.problem_relevance);
    const buyingIntentScore = parseOptionalNumber(row.buying_intent);
    const solutionFit = parseOptionalNumber(row.solution_fit);

    const contribs = [ppfContrib, spiContrib, recContrib, eqContrib].filter(
      (c): c is number => c !== null
    );
    const calculatedScoreSum =
      contribs.length === 4
        ? Number(contribs.reduce((acc, c) => acc + c, 0).toFixed(2))
        : null;

    const hasScoreDiscrepancy =
      score !== null &&
      calculatedScoreSum !== null &&
      Math.abs(score - calculatedScoreSum) > 0.06;

    const duplicateFlag = row.duplicate_flag?.trim() || null;
    const sourceValidationStatus = row.source_validation_status?.trim() || null;
    const authorPostCount = parseOptionalNumber(row.author_post_count);
    const reviewFlags = parseReviewFlags(
      row.review_flags,
      duplicateFlag,
      sourceValidationStatus,
      authorPostCount
    );

    const subredditRaw = row.subreddit?.trim() || "";
    const subreddit = subredditRaw
      ? subredditRaw.startsWith("r/")
        ? subredditRaw
        : `r/${subredditRaw}`
      : "Unknown subreddit";

    const parsedRank = parseOptionalNumber(row.rank);
    const dateVal = row.date?.trim() || null;
    let ageDays = parseOptionalNumber(row.age_days);
    if (ageDays === null && dateVal) {
      const t = new Date(dateVal).getTime();
      if (!Number.isNaN(t)) {
        ageDays = Math.max(0, Math.floor((Date.now() - t) / 86400000));
      }
    }

    prospects.push({
      id: `prospect-${i + 1}-${row.rank?.trim() || i + 1}`,
      rank: parsedRank ?? i + 1,
      score,
      tier: normalizeTier(row.tier, row.priority_tier ?? row.lead_tier),
      originalScore: parseOptionalNumber(row.original_score),
      sim: parseOptionalNumber(row.sim),
      date: dateVal,
      ageDays,
      subreddit,
      author: row.author?.trim() || "Unknown author",
      intent: normalizeIntent(row.intent),
      title: row.title?.trim() || "Untitled Reddit discussion",
      evidence: row.evidence?.trim() || "",
      who: row.who?.trim() || "",
      reason: row.reason?.trim() || "",
      outreachAngle: row.outreach_angle?.trim() || "",
      url: row.url?.trim() || "",
      problemProductFitScore: ppfScore,
      problemProductFitWeight: ppfWeight,
      problemProductFitContribution: ppfContrib,
      switchingPurchaseIntentScore: spiScore,
      switchingPurchaseIntentWeight: spiWeight,
      switchingPurchaseIntentContribution: spiContrib,
      recencyScore: recScore,
      recencyWeight: recWeight,
      recencyContribution: recContrib,
      evidenceQualityScore: eqScore,
      evidenceQualityWeight: eqWeight,
      evidenceQualityContribution: eqContrib,
      buyerFit,
      problemRelevance,
      buyingIntentScore,
      solutionFit,
      confidence: row.confidence?.trim() || null,
      intentClassification: row.intent_classification?.trim() || null,
      opportunityTiming: row.opportunity_timing?.trim() || null,
      outreachRecommendation: row.outreach_recommendation?.trim() || null,
      problemExperienced: row.problem_experienced?.trim() || null,
      whyQualifies: row.why_qualifies?.trim() || null,
      productConnection: row.product_connection?.trim() || null,
      connectionType: row.connection_type?.trim() || null,
      evidenceEstablishes: row.evidence_establishes?.trim() || null,
      evidenceDoesNotEstablish: row.evidence_does_not_establish?.trim() || null,
      retrievalStrategies: parseListField(row.retrieval_strategies),
      authorPostCount,
      duplicateFlag,
      reviewFlags,
      rankingRationale: row.ranking_rationale?.trim() || null,
      scoringAsOf: row.scoring_as_of?.trim() || null,
      sourceValidationStatus,
      calculatedScoreSum,
      hasScoreDiscrepancy,
      raw: row,
    });
  }

  return {
    prospects,
    totalRows: prospects.length,
    skippedRows,
    warnings,
    columnsFound,
  };
}
