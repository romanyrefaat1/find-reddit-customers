"use client";

import { AlertTriangle, Calendar, ExternalLink, MessageSquareQuote, ShieldAlert, User } from "lucide-react";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from "@/components/ui/sheet";
import { formatShortDate, isSafeExternalUrl } from "@/lib/utils";
import type { ProspectRecord } from "@/types/prospect";
import { ScoreBreakdown } from "./score-breakdown";

interface ProspectDetailsProps {
  prospect: ProspectRecord | null;
  open: boolean;
  onOpenChange: (open: boolean) => void;
}

function getTierBadgeVariant(tier: string | null) {
  if (tier === "A") return "tierA" as const;
  if (tier === "B") return "tierB" as const;
  if (tier === "C") return "tierC" as const;
  return "tierD" as const;
}

export function ProspectDetails({
  prospect,
  open,
  onOpenChange,
}: ProspectDetailsProps) {
  if (!prospect) return null;

  const hasValidUrl = isSafeExternalUrl(prospect.url);
  const hasWarnings =
    prospect.reviewFlags.length > 0 ||
    (prospect.sourceValidationStatus &&
      prospect.sourceValidationStatus.toLowerCase() !== "verified");

  return (
    <Sheet open={open} onOpenChange={onOpenChange}>
      <SheetContent
        side="right"
        className="w-full overflow-y-auto sm:max-w-xl"
      >
        <SheetHeader className="border-b border-border pb-4 pr-6">
          <div className="flex flex-wrap items-center gap-2">
            {prospect.rank !== null && (
              <Badge variant="outline" className="font-mono">
                Rank #{prospect.rank}
              </Badge>
            )}
            {prospect.tier && (
              <Badge variant={getTierBadgeVariant(prospect.tier)}>
                Tier {prospect.tier}
              </Badge>
            )}
            <Badge variant="secondary" className="font-mono">
              {prospect.subreddit}
            </Badge>
            <Badge variant="outline">{prospect.intent}</Badge>
            {prospect.confidence && (
              <Badge variant="outline" className="capitalize">
                {prospect.confidence} confidence
              </Badge>
            )}
            {prospect.outreachRecommendation && (
              <Badge variant="default" className="capitalize">
                Action: {prospect.outreachRecommendation}
              </Badge>
            )}
          </div>

          <SheetTitle className="pt-2 text-base leading-snug text-foreground">
            {prospect.title}
          </SheetTitle>

          <SheetDescription className="flex flex-wrap items-center gap-x-4 gap-y-1 pt-1 text-xs">
            <span className="inline-flex items-center gap-1">
              <User className="h-3.5 w-3.5" />
              {prospect.author}
            </span>
            <span className="inline-flex items-center gap-1">
              <Calendar className="h-3.5 w-3.5" />
              {formatShortDate(prospect.date)}
              {prospect.ageDays !== null ? ` (${prospect.ageDays}d ago)` : ""}
            </span>
            {prospect.opportunityTiming && (
              <span className="capitalize text-muted-foreground">
                Timing: {prospect.opportunityTiming}
              </span>
            )}
          </SheetDescription>
        </SheetHeader>

        <div className="mt-5 space-y-6">
          {/* Open Reddit link */}
          <div className="flex items-center justify-between gap-3 rounded-md border border-border bg-background p-3.5">
            <div className="min-w-0">
              <p className="text-xs font-medium text-foreground">
                Original Reddit discussion
              </p>
              <p className="truncate text-xs text-muted-foreground">
                {hasValidUrl
                  ? prospect.url
                  : "Original URL missing or invalid in CSV"}
              </p>
            </div>
            {hasValidUrl ? (
              <Button size="sm" asChild className="shrink-0">
                <a
                  href={prospect.url}
                  target="_blank"
                  rel="noopener noreferrer"
                >
                  Open Reddit discussion
                  <ExternalLink className="h-3.5 w-3.5" />
                </a>
              </Button>
            ) : (
              <Button size="sm" variant="outline" disabled className="shrink-0">
                Unavailable
              </Button>
            )}
          </div>

          {/* Review warnings */}
          {hasWarnings && (
            <Alert variant="warning">
              <AlertTriangle className="h-4 w-4" />
              <AlertTitle>Review &amp; verification notes</AlertTitle>
              <AlertDescription className="space-y-1 text-xs">
                {prospect.reviewFlags.map((flag) => (
                  <p key={flag}>• {flag}</p>
                ))}
                {prospect.sourceValidationStatus &&
                  prospect.sourceValidationStatus.toLowerCase() !==
                    "verified" && (
                    <p>
                      • Source validation status:{" "}
                      <span className="font-mono">
                        {prospect.sourceValidationStatus}
                      </span>
                    </p>
                  )}
                <p className="pt-1 text-muted-foreground">
                  A high score indicates a strong discussion signal, not a
                  guaranteed buyer. Verify the full thread before outreach.
                </p>
              </AlertDescription>
            </Alert>
          )}

          {/* Evidence & Qualification Reasoning */}
          <section className="space-y-3">
            <h4 className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-muted-foreground">
              <MessageSquareQuote className="h-3.5 w-3.5 text-primary" />
              Evidence &amp; Qualification
            </h4>

            {prospect.evidence ? (
              <blockquote className="rounded-md border border-border bg-background p-3.5 text-sm leading-relaxed text-foreground">
                {prospect.evidence}
              </blockquote>
            ) : (
              <p className="rounded-md border border-dashed border-border p-3 text-xs text-muted-foreground">
                No direct evidence excerpt was recorded for this row.
              </p>
            )}

            {(prospect.evidenceEstablishes || prospect.evidenceDoesNotEstablish) && (
              <div className="grid gap-3 sm:grid-cols-2">
                {prospect.evidenceEstablishes && (
                  <div className="rounded-md border border-border bg-background p-3.5">
                    <p className="text-xs font-medium text-primary">
                      What evidence establishes
                    </p>
                    <p className="mt-1 text-xs leading-relaxed text-foreground">
                      {prospect.evidenceEstablishes}
                    </p>
                  </div>
                )}
                {prospect.evidenceDoesNotEstablish && (
                  <div className="rounded-md border border-border bg-background p-3.5">
                    <p className="text-xs font-medium text-muted-foreground">
                      What it does not establish
                    </p>
                    <p className="mt-1 text-xs leading-relaxed text-foreground">
                      {prospect.evidenceDoesNotEstablish}
                    </p>
                  </div>
                )}
              </div>
            )}

            <div className="grid gap-3 sm:grid-cols-2">
              <div className="rounded-md border border-border bg-background p-3.5">
                <p className="text-xs font-medium text-muted-foreground">
                  Who they appear to be
                </p>
                <p className="mt-1 text-sm text-foreground">
                  {prospect.who || "Not specified"}
                </p>
              </div>
              <div className="rounded-md border border-border bg-background p-3.5">
                <p className="text-xs font-medium text-muted-foreground">
                  Why they qualify
                </p>
                <p className="mt-1 text-sm text-foreground">
                  {prospect.whyQualifies ||
                    prospect.reason ||
                    prospect.rankingRationale ||
                    "Not specified"}
                </p>
              </div>
            </div>

            {(prospect.problemExperienced || prospect.productConnection) && (
              <div className="grid gap-3 sm:grid-cols-2">
                {prospect.problemExperienced && (
                  <div className="rounded-md border border-border bg-background p-3.5">
                    <p className="text-xs font-medium text-muted-foreground">
                      Problem experienced
                    </p>
                    <p className="mt-1 text-xs leading-relaxed text-foreground">
                      {prospect.problemExperienced}
                    </p>
                  </div>
                )}
                {prospect.productConnection && (
                  <div className="rounded-md border border-border bg-background p-3.5">
                    <p className="text-xs font-medium text-muted-foreground">
                      Product connection{" "}
                      {prospect.connectionType
                        ? `(${prospect.connectionType})`
                        : ""}
                    </p>
                    <p className="mt-1 text-xs leading-relaxed text-foreground">
                      {prospect.productConnection}
                    </p>
                  </div>
                )}
              </div>
            )}
          </section>

          {/* Suggested outreach */}
          <section className="space-y-2">
            <h4 className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
              Suggested outreach
            </h4>
            <div className="rounded-md border border-primary/20 bg-primary-soft/35 p-3.5 text-sm leading-relaxed text-foreground">
              {prospect.outreachAngle ||
                "No outreach angle generated for this row."}
            </div>
          </section>

          {/* Scoring breakdown */}
          <section className="rounded-md border border-border bg-background p-4">
            <ScoreBreakdown prospect={prospect} />
          </section>

          {prospect.retrievalStrategies.length > 0 && (
            <div className="flex flex-wrap items-center gap-1.5 text-xs text-muted-foreground">
              <span>Discovered via:</span>
              {prospect.retrievalStrategies.map((st) => (
                <Badge key={st} variant="outline" className="text-[11px]">
                  {st}
                </Badge>
              ))}
            </div>
          )}

          <div className="flex items-start gap-2 rounded-md border border-border bg-surface-subtle/50 p-3 text-xs text-muted-foreground">
            <ShieldAlert className="mt-0.5 h-3.5 w-3.5 shrink-0 text-muted-foreground" />
            <span>
              Scores reflect automated evaluation of public discussion signals,
              not guaranteed purchasing intent.
            </span>
          </div>
        </div>
      </SheetContent>
    </Sheet>
  );
}
