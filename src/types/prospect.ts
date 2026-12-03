export type RankingTier = "A" | "B" | "C" | "D" | string;

export interface ScoringComponent {
  key:
    | "problem_product_fit"
    | "switching_purchase_intent"
    | "recency"
    | "evidence_quality";
  label: string;
  rawScore: number | null;
  weight: number | null;
  contribution: number | null;
}

export interface ProspectRecord {
  id: string;
  rank: number | null;
  score: number | null;
  tier: RankingTier | null;
  originalScore: number | null;
  sim: number | null;
  date: string | null;
  ageDays: number | null;
  subreddit: string;
  author: string;
  intent: string;
  title: string;
  evidence: string;
  who: string;
  reason: string;
  outreachAngle: string;
  url: string;
  // Legacy 4-factor scoring fields (v7 / demo)
  problemProductFitScore: number | null;
  problemProductFitWeight: number | null;
  problemProductFitContribution: number | null;
  switchingPurchaseIntentScore: number | null;
  switchingPurchaseIntentWeight: number | null;
  switchingPurchaseIntentContribution: number | null;
  recencyScore: number | null;
  recencyWeight: number | null;
  recencyContribution: number | null;
  evidenceQualityScore: number | null;
  evidenceQualityWeight: number | null;
  evidenceQualityContribution: number | null;
  // v8.0 5-dimension independent scoring & qualification fields
  buyerFit: number | null;
  problemRelevance: number | null;
  buyingIntentScore: number | null;
  solutionFit: number | null;
  confidence: string | null;
  intentClassification: string | null;
  opportunityTiming: string | null;
  outreachRecommendation: string | null;
  problemExperienced: string | null;
  whyQualifies: string | null;
  productConnection: string | null;
  connectionType: string | null;
  evidenceEstablishes: string | null;
  evidenceDoesNotEstablish: string | null;
  retrievalStrategies: string[];
  authorPostCount: number | null;
  // Flags & metadata
  duplicateFlag: string | null;
  reviewFlags: string[];
  rankingRationale: string | null;
  scoringAsOf: string | null;
  sourceValidationStatus: string | null;
  calculatedScoreSum: number | null;
  hasScoreDiscrepancy: boolean;
  raw: Record<string, string>;
}

export interface CsvParseSummary {
  prospects: ProspectRecord[];
  totalRows: number;
  skippedRows: number;
  warnings: string[];
  columnsFound: string[];
}
