"use client";

import { useState } from "react";
import Link from "next/link";
import { AnimatePresence, motion } from "framer-motion";
import { ArrowRight, ChevronDown, ChevronUp, Info } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

interface SampleProspect {
  id: string;
  rank: number;
  score: number;
  tier: "A" | "B" | "C";
  subreddit: string;
  intent: string;
  title: string;
  evidence: string;
  who: string;
  outreachAngle: string;
  breakdown: {
    fit: number;
    intent: number;
    recency: number;
    evidence: number;
  };
}

const ILLUSTRATIVE_PROSPECTS: SampleProspect[] = [
  {
    id: "sample-1",
    rank: 1,
    score: 9.35,
    tier: "A",
    subreddit: "r/saas",
    intent: "Looking for alternatives",
    title:
      "Our onboarding checklist tool is breaking when clients upload tax docs — what are teams using instead?",
    evidence:
      "\"We've lost two enterprise pilots this month because clients get stuck on step 3 of our intake portal and email us PDFs instead. Happy to pay $100-300/mo for something that just works out of the box.\"",
    who: "Operations lead at a 14-person B2B bookkeeping SaaS",
    outreachAngle:
      "Lead with a concise walkthrough of automated client intake portals with magic-link uploads and zero-login reminders.",
    breakdown: { fit: 9.6, intent: 9.5, recency: 9.6, evidence: 8.1 },
  },
  {
    id: "sample-2",
    rank: 2,
    score: 9.05,
    tier: "A",
    subreddit: "r/smallbusiness",
    intent: "Asking for help",
    title:
      "How do you chase clients for missing onboarding files without sounding like a nagging debt collector?",
    evidence:
      "\"Every Monday I spend 3 hours copying and pasting follow-up emails to new retainer clients who still haven't sent logo assets or W-9s. There has to be a cleaner workflow than spreadsheets + Gmail.\"",
    who: "Founder of a boutique digital marketing agency (8 employees)",
    outreachAngle:
      "Share how automated, branded reminder sequences replace manual Monday follow-ups without feeling pushy.",
    breakdown: { fit: 9.4, intent: 8.8, recency: 9.2, evidence: 8.5 },
  },
  {
    id: "sample-3",
    rank: 3,
    score: 8.2,
    tier: "B",
    subreddit: "r/ecommerce",
    intent: "Complaining",
    title:
      "Why do B2B wholesale buyers still struggle with basic vendor onboarding forms?",
    evidence:
      "\"Our wholesale partners abandon our Google Form halfway through because they can't save progress and come back later with their resale certificate.\"",
    who: "Wholesale operations manager at a specialty coffee roaster",
    outreachAngle:
      "Highlight save-and-resume client portals that let wholesale buyers upload certificates across multiple sessions.",
    breakdown: { fit: 8.6, intent: 7.8, recency: 7.8, evidence: 8.3 },
  },
  {
    id: "sample-4",
    rank: 4,
    score: 6.75,
    tier: "C",
    subreddit: "r/entrepreneur",
    intent: "Feature request",
    title:
      "Wish Typeform had a real client progress tracker attached to each submission",
    evidence:
      "\"We use Typeform for intake, then manually update a Notion tracker when documents arrive. Feels like two tools doing one job.\"",
    who: "Solo fractional CFO & tax advisor",
    outreachAngle:
      "Position as a single link combining intake forms and live milestone tracking (verify if Zapier workaround already exists).",
    breakdown: { fit: 7.5, intent: 6.2, recency: 5.2, evidence: 7.4 },
  },
];

function getTierBadgeVariant(tier: SampleProspect["tier"]) {
  if (tier === "A") return "tierA" as const;
  if (tier === "B") return "tierB" as const;
  return "tierC" as const;
}

export function SampleResultsSection() {
  const [expandedId, setExpandedId] = useState<string>("sample-1");

  return (
    <section
      id="sample-results"
      className="border-b border-border bg-background py-16 sm:py-20"
    >
      <div className="mx-auto max-w-6xl px-4 sm:px-6 lg:px-8">
        <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-end">
          <div className="max-w-2xl">
            <p className="text-xs font-semibold uppercase tracking-wider text-primary">
              Sample results
            </p>
            <h2 className="mt-2 text-2xl font-semibold tracking-tight text-foreground sm:text-3xl">
              Transparent scoring and real evidence excerpts
            </h2>
            <p className="mt-3 text-base text-muted-foreground">
              Click any row below to inspect the exact evidence, inferred buyer
              profile, suggested outreach angle, and 4-factor score breakdown.
            </p>
          </div>
          <div className="inline-flex items-center gap-1.5 rounded-md border border-border bg-surface px-3 py-1.5 text-xs text-muted-foreground">
            <Info className="h-3.5 w-3.5 text-primary" />
            <span>Illustrative synthetic dataset</span>
          </div>
        </div>

        {/* Interactive results preview */}
        <div className="mt-8 overflow-hidden rounded-lg border border-border bg-surface shadow-card">
          <div className="hidden grid-cols-12 border-b border-border bg-surface-subtle/70 px-5 py-3 text-xs font-medium uppercase tracking-wider text-muted-foreground md:grid">
            <div className="col-span-1">Score</div>
            <div className="col-span-1">Tier</div>
            <div className="col-span-2">Subreddit</div>
            <div className="col-span-2">Intent</div>
            <div className="col-span-5">Post title &amp; brief evidence</div>
            <div className="col-span-1 text-right">Details</div>
          </div>

          <div className="divide-y divide-border">
            {ILLUSTRATIVE_PROSPECTS.map((item) => {
              const isOpen = expandedId === item.id;
              return (
                <div key={item.id} className="bg-surface">
                  <button
                    type="button"
                    aria-expanded={isOpen}
                    onClick={() =>
                      setExpandedId(isOpen ? "" : item.id)
                    }
                    className={cn(
                      "w-full px-4 py-4 text-left transition-colors sm:px-5",
                      isOpen ? "bg-primary-soft/30" : "hover:bg-surface-subtle/50"
                    )}
                  >
                    <div className="grid grid-cols-1 gap-3 md:grid-cols-12 md:items-center md:gap-2">
                      <div className="flex items-center justify-between md:col-span-2 md:grid md:grid-cols-2 md:items-center">
                        <span className="font-mono text-sm font-semibold text-foreground">
                          {item.score.toFixed(2)}
                          <span className="text-xs font-normal text-muted-foreground">
                            /10
                          </span>
                        </span>
                        <Badge variant={getTierBadgeVariant(item.tier)}>
                          Tier {item.tier}
                        </Badge>
                      </div>

                      <div className="flex items-center gap-2 md:col-span-4 md:grid md:grid-cols-2">
                        <span className="font-mono text-xs font-medium text-foreground">
                          {item.subreddit}
                        </span>
                        <span className="text-xs text-muted-foreground">
                          {item.intent}
                        </span>
                      </div>

                      <div className="md:col-span-5 md:pr-4">
                        <p className="text-sm font-medium text-foreground line-clamp-1">
                          {item.title}
                        </p>
                        <p className="mt-0.5 text-xs text-muted-foreground line-clamp-1">
                          {item.evidence}
                        </p>
                      </div>

                      <div className="hidden justify-end md:col-span-1 md:flex">
                        <span className="inline-flex h-7 w-7 items-center justify-center rounded-md border border-border bg-surface text-muted-foreground">
                          {isOpen ? (
                            <ChevronUp className="h-4 w-4" />
                          ) : (
                            <ChevronDown className="h-4 w-4" />
                          )}
                        </span>
                      </div>
                    </div>
                  </button>

                  <AnimatePresence initial={false}>
                    {isOpen && (
                      <motion.div
                        initial={{ height: 0, opacity: 0 }}
                        animate={{ height: "auto", opacity: 1 }}
                        exit={{ height: 0, opacity: 0 }}
                        transition={{ duration: 0.2, ease: "easeOut" }}
                        className="overflow-hidden border-t border-border/70 bg-surface-subtle/35"
                      >
                        <div className="grid gap-5 px-4 py-5 sm:px-5 lg:grid-cols-12">
                          <div className="space-y-3 lg:col-span-7">
                            <div>
                              <p className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                                Evidence excerpt
                              </p>
                              <blockquote className="mt-1.5 rounded-md border border-border bg-surface p-3 text-sm leading-relaxed text-foreground">
                                {item.evidence}
                              </blockquote>
                            </div>
                            <div className="grid gap-3 sm:grid-cols-2">
                              <div className="rounded-md border border-border bg-surface p-3">
                                <p className="text-xs font-medium text-muted-foreground">
                                  Who they appear to be
                                </p>
                                <p className="mt-1 text-sm text-foreground">
                                  {item.who}
                                </p>
                              </div>
                              <div className="rounded-md border border-border bg-surface p-3">
                                <p className="text-xs font-medium text-muted-foreground">
                                  Suggested outreach angle
                                </p>
                                <p className="mt-1 text-sm text-foreground">
                                  {item.outreachAngle}
                                </p>
                              </div>
                            </div>
                          </div>

                          <div className="rounded-md border border-border bg-surface p-4 lg:col-span-5">
                            <p className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                              4-Factor Score Breakdown
                            </p>
                            <div className="mt-3 space-y-2.5 text-xs">
                              {[
                                {
                                  label: "Problem-product fit (40%)",
                                  val: item.breakdown.fit,
                                },
                                {
                                  label: "Switching / purchase intent (30%)",
                                  val: item.breakdown.intent,
                                },
                                {
                                  label: "Recency (15%)",
                                  val: item.breakdown.recency,
                                },
                                {
                                  label: "Evidence quality (15%)",
                                  val: item.breakdown.evidence,
                                },
                              ].map((factor) => (
                                <div key={factor.label} className="space-y-1">
                                  <div className="flex justify-between">
                                    <span className="text-muted-foreground">
                                      {factor.label}
                                    </span>
                                    <span className="font-mono font-medium text-foreground">
                                      {factor.val.toFixed(1)} / 10
                                    </span>
                                  </div>
                                  <div className="h-1.5 w-full overflow-hidden rounded-full bg-surface-subtle">
                                    <div
                                      className="h-full rounded-full bg-primary"
                                      style={{
                                        width: `${Math.min(100, factor.val * 10)}%`,
                                      }}
                                    />
                                  </div>
                                </div>
                              ))}
                            </div>
                          </div>
                        </div>
                      </motion.div>
                    )}
                  </AnimatePresence>
                </div>
              );
            })}
          </div>
        </div>

        <div className="mt-8 flex flex-col items-start justify-between gap-4 rounded-lg border border-border bg-surface p-5 sm:flex-row sm:items-center">
          <div>
            <p className="text-sm font-semibold text-foreground">
              Want to explore the full 3-tab results workspace?
            </p>
            <p className="mt-0.5 text-sm text-muted-foreground">
              Inspect a complete demo run with CSV filtering, Markdown report,
              and execution log—or start your own run.
            </p>
          </div>
          <div className="flex flex-wrap gap-3">
            <Button variant="outline" asChild>
              <Link href="/app/runs/demo-run-001">Open demo workspace</Link>
            </Button>
            <Button asChild>
              <Link href="/app/new">
                Start a research run
                <ArrowRight className="h-4 w-4" />
              </Link>
            </Button>
          </div>
        </div>
      </div>
    </section>
  );
}
