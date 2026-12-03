import Papa from "papaparse";
import type { CsvParseSummary, ProspectRecord } from "@/types/prospect";

function parseOptionalNumber(val: string | undefined): number | null {
  if (val === undefined || val === null) return null;
  const trimmed = val.trim();
  if (!trimmed) return null;
  const num = Number(trimmed);
  return Number.isFinite(num) ? num : null;
}

function parseReviewFlags(rawFlags: string | undefined, duplicateFlag: string | null, validationStatus: string | null): string[] {
  const flags: string[] = [];
  if (duplicateFlag && duplicateFlag.trim() && duplicateFlag.trim().toLowerCase() !== "false" && duplicateFlag.trim().toLowerCase() !== "no" && duplicateFlag.trim() !== "0") {
    flags.push(
      duplicateFlag.trim().toLowerCase() === "true"
        ? "Possible duplicate conversation"
        : duplicateFlag.trim()
    );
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

function normalizeTier(rawTier: string | undefined): string | null {
  if (!rawTier) return null;
  const upper = rawTier.trim().toUpperCase();
  if (!upper) return null;
  if (["A", "B", "C", "D"].includes(upper)) return upper;
  if (upper.startsWith("A")) return "A";
  if (upper.startsWith("B")) return "B";
  if (upper.startsWith("C")) return "C";
  if (upper.startsWith("D")) return "D";
  return upper;
}

/**
 * Parses results.csv using Papa Parse.
 * Tolerates missing optional columns, additional future columns, quoted values,
 * embedded commas, escaped quotation marks, and multiline values.
 * Never overwrites the agent's supplied final score; flags discrepancies if > 0.05.
 */
export function parseProspectsCsv(csvText: string | null | undefined): CsvParseSummary {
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
    const spiContrib = parseOptionalNumber(row.switching_purchase_intent_contribution);

    const recScore = parseOptionalNumber(row.recency_score);
    const recWeight = parseOptionalNumber(row.recency_weight);
    const recContrib = parseOptionalNumber(row.recency_contribution);

    const eqScore = parseOptionalNumber(row.evidence_quality_score);
    const eqWeight = parseOptionalNumber(row.evidence_quality_weight);
    const eqContrib = parseOptionalNumber(row.evidence_quality_contribution);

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
    const reviewFlags = parseReviewFlags(
      row.review_flags,
      duplicateFlag,
      sourceValidationStatus
    );

    const subredditRaw = row.subreddit?.trim() || "";
    const subreddit = subredditRaw
      ? subredditRaw.startsWith("r/")
        ? subredditRaw
        : `r/${subredditRaw}`
      : "Unknown subreddit";

    prospects.push({
      id: `prospect-${i + 1}-${row.rank?.trim() || i + 1}`,
      rank: parseOptionalNumber(row.rank),
      score,
      tier: normalizeTier(row.tier),
      originalScore: parseOptionalNumber(row.original_score),
      sim: parseOptionalNumber(row.sim),
      date: row.date?.trim() || null,
      ageDays: parseOptionalNumber(row.age_days),
      subreddit,
      author: row.author?.trim() || "Unknown author",
      intent: row.intent?.trim() || "Unspecified",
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
