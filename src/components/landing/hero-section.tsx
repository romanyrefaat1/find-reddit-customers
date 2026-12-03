"use client";

import { useState } from "react";
import Link from "next/link";
import { motion } from "framer-motion";
import { ArrowRight, CheckCircle2, FileSpreadsheet, FileText, Terminal } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

const HERO_PREVIEW_ROWS = [
  {
    rank: "01",
    prospect: "r/saas discussion",
    intent: "Asking for help",
    score: "9.4",
    tier: "A",
    snippet:
      "\"We've lost two pilots because clients get stuck uploading docs on step 3. Happy to pay for something simpler.\"",
  },
  {
    rank: "02",
    prospect: "r/startups discussion",
    intent: "Looking for alternatives",
    score: "8.9",
    tier: "A",
    snippet:
      "\"Evaluating client portal tools this week for 40+ B2B accounts—current Notion setup breaks permissions.\"",
  },
  {
    rank: "03",
    prospect: "r/smallbusiness discussion",
    intent: "Complaining",
    score: "8.2",
    tier: "B",
    snippet:
      "\"Every Monday I spend 3 hours chasing clients for W-9s and logo files over Gmail and spreadsheets.\"",
  },
];

export function HeroSection() {
  const [selectedIndex, setSelectedIndex] = useState(0);

  return (
    <section className="relative border-b border-border bg-background">
      <div className="mx-auto max-w-6xl px-4 py-14 sm:px-6 sm:py-20 lg:px-8 lg:py-24">
        <div className="grid items-center gap-12 lg:grid-cols-12 lg:gap-10">
          {/* Left column: Copy & CTAs */}
          <motion.div
            initial={{ opacity: 0, y: 12 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.35, ease: "easeOut" }}
            className="lg:col-span-6"
          >
            <div className="inline-flex items-center gap-2 rounded-full border border-border bg-surface px-3 py-1 text-xs font-medium text-muted-foreground shadow-subtle">
              <span className="h-1.5 w-1.5 rounded-full bg-primary" />
              Customer discovery for B2B &amp; SaaS teams
            </div>

            <h1 className="mt-5 text-3xl font-semibold tracking-tight text-foreground sm:text-4xl lg:text-[42px] lg:leading-[1.15]">
              Find customers where they&apos;re already talking about their
              problems.
            </h1>

            <p className="mt-4 max-w-xl text-base leading-relaxed text-muted-foreground sm:text-[17px]">
              Give us your website and target audience. Our research agent
              discovers relevant Reddit conversations, identifies potential
              customers, and ranks the opportunities worth pursuing.
            </p>

            <div className="mt-7 flex flex-col gap-3 sm:flex-row sm:items-center">
              <Button size="lg" asChild>
                <Link href="/app/new">
                  Find potential customers
                  <ArrowRight className="h-4 w-4" />
                </Link>
              </Button>
              <Button size="lg" variant="outline" asChild>
                <Link href="#sample-results">Explore sample results</Link>
              </Button>
            </div>

            <div className="mt-6 flex flex-wrap items-center gap-x-5 gap-y-2 text-xs text-muted-foreground">
              <span className="inline-flex items-center gap-1.5">
                <CheckCircle2 className="h-3.5 w-3.5 text-primary" />
                One research run. Three actionable deliverables. No monthly
                commitment.
              </span>
            </div>
          </motion.div>

          {/* Right column: Interactive software preview */}
          <motion.div
            initial={{ opacity: 0, y: 14 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.4, delay: 0.08, ease: "easeOut" }}
            className="lg:col-span-6"
          >
            <div className="overflow-hidden rounded-lg border border-border bg-surface shadow-elevated">
              {/* Top window bar */}
              <div className="flex items-center justify-between border-b border-border bg-surface-subtle/70 px-4 py-3">
                <div className="flex items-center gap-2">
                  <span className="h-2 w-2 rounded-full bg-primary" />
                  <span className="text-xs font-medium text-foreground">
                    Research report preview
                  </span>
                </div>
                <Badge variant="outline" className="text-[11px] font-normal">
                  Illustrative sample
                </Badge>
              </div>

              {/* Ranked prospect preview table */}
              <div className="divide-y divide-border">
                <div className="grid grid-cols-12 bg-surface-subtle/40 px-4 py-2 text-[11px] font-medium uppercase tracking-wider text-muted-foreground">
                  <div className="col-span-2">Rank</div>
                  <div className="col-span-5">Prospect</div>
                  <div className="col-span-3">Intent</div>
                  <div className="col-span-2 text-right">Score</div>
                </div>

                {HERO_PREVIEW_ROWS.map((row, idx) => {
                  const isActive = idx === selectedIndex;
                  return (
                    <button
                      key={row.rank}
                      type="button"
                      onClick={() => setSelectedIndex(idx)}
                      className={cn(
                        "w-full text-left transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-primary",
                        isActive
                          ? "bg-primary-soft/45"
                          : "bg-surface hover:bg-surface-subtle/50"
                      )}
                    >
                      <div className="grid grid-cols-12 items-center px-4 py-3 text-sm">
                        <div className="col-span-2 font-mono text-xs font-medium text-muted-foreground">
                          {row.rank}
                        </div>
                        <div className="col-span-5 pr-2 font-medium text-foreground truncate">
                          {row.prospect}
                        </div>
                        <div className="col-span-3 pr-2">
                          <span className="inline-block truncate text-xs text-muted-foreground">
                            {row.intent}
                          </span>
                        </div>
                        <div className="col-span-2 text-right font-mono text-sm font-semibold text-primary">
                          {row.score}
                        </div>
                      </div>
                      {isActive && (
                        <div className="border-t border-border/60 bg-surface/80 px-4 py-2.5 text-xs leading-relaxed text-muted-foreground">
                          <span className="font-medium text-foreground">
                            Evidence excerpt:{" "}
                          </span>
                          {row.snippet}
                        </div>
                      )}
                    </button>
                  );
                })}
              </div>

              {/* Deliverable strip */}
              <div className="flex flex-wrap items-center justify-between gap-2 border-t border-border bg-surface-subtle/50 px-4 py-2.5 text-xs text-muted-foreground">
                <span>Included deliverables:</span>
                <div className="flex items-center gap-3 font-mono text-[11px] text-foreground">
                  <span className="inline-flex items-center gap-1">
                    <FileSpreadsheet className="h-3.5 w-3.5 text-primary" />
                    results.csv
                  </span>
                  <span className="inline-flex items-center gap-1">
                    <FileText className="h-3.5 w-3.5 text-primary" />
                    results.md
                  </span>
                  <span className="inline-flex items-center gap-1">
                    <Terminal className="h-3.5 w-3.5 text-primary" />
                    log.md
                  </span>
                </div>
              </div>
            </div>
          </motion.div>
        </div>
      </div>
    </section>
  );
}
