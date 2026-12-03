import { AlertTriangle } from "lucide-react";
import { BRAND_CONFIG } from "@/config/brand";
import { Alert, AlertDescription } from "@/components/ui/alert";
import type { ProspectRecord } from "@/types/prospect";

interface ScoreBreakdownProps {
  prospect: ProspectRecord;
}

export function ScoreBreakdown({ prospect }: ScoreBreakdownProps) {
  const factors = [
    {
      key: "problem_product_fit",
      label: BRAND_CONFIG.scoringFactors[0].label,
      defaultWeight: BRAND_CONFIG.scoringFactors[0].weight,
      rawScore: prospect.problemProductFitScore,
      weight: prospect.problemProductFitWeight,
      contribution: prospect.problemProductFitContribution,
    },
    {
      key: "switching_purchase_intent",
      label: BRAND_CONFIG.scoringFactors[1].label,
      defaultWeight: BRAND_CONFIG.scoringFactors[1].weight,
      rawScore: prospect.switchingPurchaseIntentScore,
      weight: prospect.switchingPurchaseIntentWeight,
      contribution: prospect.switchingPurchaseIntentContribution,
    },
    {
      key: "recency",
      label: BRAND_CONFIG.scoringFactors[2].label,
      defaultWeight: BRAND_CONFIG.scoringFactors[2].weight,
      rawScore: prospect.recencyScore,
      weight: prospect.recencyWeight,
      contribution: prospect.recencyContribution,
    },
    {
      key: "evidence_quality",
      label: BRAND_CONFIG.scoringFactors[3].label,
      defaultWeight: BRAND_CONFIG.scoringFactors[3].weight,
      rawScore: prospect.evidenceQualityScore,
      weight: prospect.evidenceQualityWeight,
      contribution: prospect.evidenceQualityContribution,
    },
  ];

  return (
    <div className="space-y-4">
      <div className="flex items-baseline justify-between border-b border-border pb-2.5">
        <div>
          <p className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
            Scoring breakdown
          </p>
          {prospect.scoringAsOf && (
            <p className="text-[11px] text-muted-foreground">
              Scored as of {prospect.scoringAsOf}
            </p>
          )}
        </div>
        <div className="text-right">
          <span className="font-mono text-lg font-semibold text-primary">
            {prospect.score !== null ? `${prospect.score.toFixed(2)} / 10` : "—"}
          </span>
          {prospect.sim !== null && (
            <p className="text-[11px] text-muted-foreground">
              Semantic similarity: {prospect.sim.toFixed(2)}
            </p>
          )}
        </div>
      </div>

      <div className="space-y-3">
        {factors.map((f) => {
          const effectiveWeight = f.weight ?? f.defaultWeight;
          const weightPct = `${Math.round(effectiveWeight * 100)}%`;
          return (
            <div key={f.key} className="space-y-1.5">
              <div className="flex items-center justify-between gap-2 text-xs">
                <span className="font-medium text-foreground">
                  {f.label}{" "}
                  <span className="font-normal text-muted-foreground">
                    ({weightPct})
                  </span>
                </span>
                <div className="flex items-center gap-3 font-mono text-xs">
                  <span className="text-muted-foreground">
                    Raw:{" "}
                    <strong className="text-foreground">
                      {f.rawScore !== null ? f.rawScore.toFixed(1) : "—"}
                    </strong>
                  </span>
                  <span className="text-primary font-medium">
                    +{f.contribution !== null ? f.contribution.toFixed(2) : "—"}
                  </span>
                </div>
              </div>
              <div className="h-1.5 w-full overflow-hidden rounded-full bg-surface-subtle">
                <div
                  className="h-full rounded-full bg-primary transition-all"
                  style={{
                    width:
                      f.rawScore !== null
                        ? `${Math.min(100, Math.max(0, f.rawScore * 10))}%`
                        : "0%",
                  }}
                />
              </div>
            </div>
          );
        })}
      </div>

      {prospect.hasScoreDiscrepancy && prospect.calculatedScoreSum !== null && (
        <Alert variant="warning" className="py-2.5 text-xs">
          <AlertTriangle className="h-3.5 w-3.5" />
          <AlertDescription className="text-xs">
            Agent-supplied total ({prospect.score?.toFixed(2)}) differs slightly
            from the sum of listed factor contributions (
            {prospect.calculatedScoreSum.toFixed(2)}). Displaying the
            authoritative score from <code className="font-mono">results.csv</code>.
          </AlertDescription>
        </Alert>
      )}
    </div>
  );
}
