"use client";

import { useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import {
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  FileSpreadsheet,
  FileStack,
  FileText,
  Globe,
  Info,
  Lock,
  SearchCheck,
  Sparkles,
  Terminal,
} from "lucide-react";
import { BrandLogo } from "@/components/navigation/brand-logo";
import { Badge } from "@/components/ui/badge";
import { BRAND_CONFIG } from "@/config/brand";
import { cn } from "@/lib/utils";
import { BetaWaitlistForm } from "./beta-waitlist-form";

const HERO_PREVIEW_ROWS = [
  {
    rank: "01",
    prospect: "r/saas discussion",
    intent: "Asking for help",
    score: "9.4",
    snippet:
      "\"We've lost two pilots because clients get stuck uploading docs on step 3. Happy to pay for something simpler.\"",
  },
  {
    rank: "02",
    prospect: "r/startups discussion",
    intent: "Looking for alternatives",
    score: "8.9",
    snippet:
      "\"Evaluating client portal tools this week for 40+ B2B accounts—current Notion setup breaks permissions.\"",
  },
  {
    rank: "03",
    prospect: "r/smallbusiness discussion",
    intent: "Complaining",
    score: "8.2",
    snippet:
      "\"Every Monday I spend 3 hours chasing clients for W-9s and logo files over Gmail and spreadsheets.\"",
  },
];

const STEPS = [
  {
    number: "01",
    title: "Tell us what you sell",
    description:
      "Provide your website and describe your ideal audience. No complex keyword lists or boolean filters required.",
    icon: Globe,
  },
  {
    number: "02",
    title: "Let the agent research",
    description:
      "The agent searches Reddit conversations and evaluates their relevance, intent, recency, and evidence quality.",
    icon: SearchCheck,
  },
  {
    number: "03",
    title: "Get actionable opportunities",
    description:
      "Receive a ranked CSV of prospects, a complete Markdown research report, and the full agent execution log.",
    icon: FileStack,
  },
];

const SAMPLE_PROSPECTS = [
  {
    id: "beta-sample-1",
    score: 9.35,
    tier: "A" as const,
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
    id: "beta-sample-2",
    score: 9.05,
    tier: "A" as const,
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
    id: "beta-sample-3",
    score: 8.2,
    tier: "B" as const,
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
];

export function BetaLanding() {
  const [selectedHeroIdx, setSelectedHeroIdx] = useState(0);
  const [expandedSampleId, setExpandedSampleId] = useState("beta-sample-1");

  return (
    <div className="flex min-h-screen flex-col bg-background">
      {/* Minimal Beta Navbar */}
      <header className="sticky top-0 z-40 border-b border-border bg-surface/95 backdrop-blur-sm">
        <div className="mx-auto flex h-16 max-w-6xl items-center justify-between px-4 sm:px-6 lg:px-8">
          <div className="flex items-center gap-3">
            <BrandLogo href="/beta" />
            <Badge variant="default" className="text-[11px]">
              Private Beta
            </Badge>
          </div>

          <nav
            aria-label="Beta page navigation"
            className="hidden items-center gap-7 md:flex"
          >
            <a
              href="#how-it-works"
              className="text-sm font-medium text-muted-foreground transition-colors hover:text-foreground"
            >
              How it works
            </a>
            <a
              href="#sample-results"
              className="text-sm font-medium text-muted-foreground transition-colors hover:text-foreground"
            >
              Sample output
            </a>
            <a
              href="#pricing"
              className="text-sm font-medium text-muted-foreground transition-colors hover:text-foreground"
            >
              Pricing
            </a>
          </nav>

          <a
            href="#waitlist"
            className="inline-flex h-9 items-center rounded-md bg-primary px-3.5 text-xs font-medium text-primary-foreground shadow-subtle transition-colors hover:bg-[#13654F]"
          >
            Join waitlist
          </a>
        </div>
      </header>

      <main className="flex-1">
        {/* Hero Section */}
        <section className="border-b border-border bg-background">
          <div className="mx-auto max-w-6xl px-4 py-14 sm:px-6 sm:py-20 lg:px-8 lg:py-24">
            <div className="grid items-center gap-12 lg:grid-cols-12 lg:gap-10">
              <motion.div
                initial={{ opacity: 0, y: 12 }}
                animate={{ opacity: 1, y: 0 }}
                transition={{ duration: 0.35, ease: "easeOut" }}
                className="lg:col-span-6"
              >
                <div className="inline-flex items-center gap-2 rounded-full border border-border bg-surface px-3 py-1 text-xs font-medium text-muted-foreground shadow-subtle">
                  <span className="h-1.5 w-1.5 rounded-full bg-primary" />
                  Early access opening soon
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

                <div className="mt-7 max-w-xl">
                  <BetaWaitlistForm idPrefix="hero-beta" />
                </div>

                <div className="mt-5 flex flex-wrap items-center gap-x-5 gap-y-2 text-xs text-muted-foreground">
                  <span className="inline-flex items-center gap-1.5">
                    <CheckCircle2 className="h-3.5 w-3.5 text-primary" />
                    One research run. Three actionable deliverables. No monthly
                    commitment.
                  </span>
                </div>
              </motion.div>

              {/* Interactive software preview */}
              <motion.div
                initial={{ opacity: 0, y: 14 }}
                animate={{ opacity: 1, y: 0 }}
                transition={{ duration: 0.4, delay: 0.08, ease: "easeOut" }}
                className="lg:col-span-6"
              >
                <div className="overflow-hidden rounded-lg border border-border bg-surface shadow-elevated">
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

                  <div className="divide-y divide-border">
                    <div className="grid grid-cols-12 bg-surface-subtle/40 px-4 py-2 text-[11px] font-medium uppercase tracking-wider text-muted-foreground">
                      <div className="col-span-2">Rank</div>
                      <div className="col-span-5">Prospect</div>
                      <div className="col-span-3">Intent</div>
                      <div className="col-span-2 text-right">Score</div>
                    </div>

                    {HERO_PREVIEW_ROWS.map((row, idx) => {
                      const isActive = idx === selectedHeroIdx;
                      return (
                        <button
                          key={row.rank}
                          type="button"
                          onClick={() => setSelectedHeroIdx(idx)}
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
                            <div className="col-span-5 truncate pr-2 font-medium text-foreground">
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

        {/* How It Works */}
        <section
          id="how-it-works"
          className="border-b border-border bg-surface py-16 sm:py-20"
        >
          <div className="mx-auto max-w-6xl px-4 sm:px-6 lg:px-8">
            <div className="max-w-2xl">
              <p className="text-xs font-semibold uppercase tracking-wider text-primary">
                How it works
              </p>
              <h2 className="mt-2 text-2xl font-semibold tracking-tight text-foreground sm:text-3xl">
                From your website to ranked buyer conversations
              </h2>
              <p className="mt-3 text-base text-muted-foreground">
                Built for customer discovery—not vanity subreddit charts. Every
                run produces structured evidence you can review immediately.
              </p>
            </div>

            <div className="mt-10 grid gap-6 md:grid-cols-3">
              {STEPS.map((step) => {
                const Icon = step.icon;
                return (
                  <div
                    key={step.number}
                    className="flex flex-col justify-between rounded-lg border border-border bg-background p-6 transition-colors hover:border-[#D3D9D5]"
                  >
                    <div>
                      <div className="flex items-center justify-between">
                        <span className="font-mono text-xs font-semibold text-primary">
                          {step.number}
                        </span>
                        <span className="flex h-8 w-8 items-center justify-center rounded-md border border-border bg-surface text-foreground">
                          <Icon className="h-4 w-4" />
                        </span>
                      </div>
                      <h3 className="mt-5 text-base font-semibold text-foreground">
                        {step.title}
                      </h3>
                      <p className="mt-2 text-sm leading-relaxed text-muted-foreground">
                        {step.description}
                      </p>
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        </section>

        {/* Sample Results */}
        <section
          id="sample-results"
          className="border-b border-border bg-background py-16 sm:py-20"
        >
          <div className="mx-auto max-w-6xl px-4 sm:px-6 lg:px-8">
            <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-end">
              <div className="max-w-2xl">
                <p className="text-xs font-semibold uppercase tracking-wider text-primary">
                  Sample output
                </p>
                <h2 className="mt-2 text-2xl font-semibold tracking-tight text-foreground sm:text-3xl">
                  Transparent scoring and real evidence excerpts
                </h2>
                <p className="mt-3 text-base text-muted-foreground">
                  Click any row below to inspect the exact evidence, inferred
                  buyer profile, suggested outreach angle, and 4-factor score
                  breakdown.
                </p>
              </div>
              <div className="inline-flex items-center gap-1.5 rounded-md border border-border bg-surface px-3 py-1.5 text-xs text-muted-foreground">
                <Info className="h-3.5 w-3.5 text-primary" />
                <span>Illustrative synthetic dataset</span>
              </div>
            </div>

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
                {SAMPLE_PROSPECTS.map((item) => {
                  const isOpen = expandedSampleId === item.id;
                  return (
                    <div key={item.id} className="bg-surface">
                      <button
                        type="button"
                        aria-expanded={isOpen}
                        onClick={() =>
                          setExpandedSampleId(isOpen ? "" : item.id)
                        }
                        className={cn(
                          "w-full px-4 py-4 text-left transition-colors sm:px-5",
                          isOpen
                            ? "bg-primary-soft/30"
                            : "hover:bg-surface-subtle/50"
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
                            <Badge
                              variant={item.tier === "A" ? "tierA" : "tierB"}
                            >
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
                            <p className="line-clamp-1 text-sm font-medium text-foreground">
                              {item.title}
                            </p>
                            <p className="mt-0.5 line-clamp-1 text-xs text-muted-foreground">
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
                                            width: `${Math.min(
                                              100,
                                              factor.val * 10
                                            )}%`,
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
          </div>
        </section>

        {/* Pricing */}
        <section
          id="pricing"
          className="border-b border-border bg-surface py-16 sm:py-20"
        >
          <div className="mx-auto max-w-6xl px-4 sm:px-6 lg:px-8">
            <div className="max-w-2xl">
              <p className="text-xs font-semibold uppercase tracking-wider text-primary">
                Planned pricing
              </p>
              <h2 className="mt-2 text-2xl font-semibold tracking-tight text-foreground sm:text-3xl">
                Simple, pay-per-run pricing
              </h2>
              <p className="mt-3 text-base text-muted-foreground">
                No monthly subscription. Both options include the exact same
                research depth, scoring, and three deliverable files.
              </p>
            </div>

            <div className="mt-10 grid gap-6 lg:grid-cols-2">
              <div className="rounded-lg border border-border bg-background p-6">
                <div className="flex items-center justify-between gap-2">
                  <div className="inline-flex items-center gap-2 text-sm font-semibold text-foreground">
                    <Lock className="h-4 w-4 text-primary" />
                    {BRAND_CONFIG.pricing.private.label}
                  </div>
                  <Badge variant="outline">Standard</Badge>
                </div>
                <div className="mt-4 flex items-baseline gap-2">
                  <span className="text-3xl font-semibold tracking-tight text-foreground">
                    {BRAND_CONFIG.pricing.private.priceFormatted}
                  </span>
                  <span className="text-sm text-muted-foreground">
                    per research run
                  </span>
                </div>
                <p className="mt-2 text-sm font-medium text-foreground">
                  {BRAND_CONFIG.pricing.private.description}
                </p>
                <ul className="mt-4 space-y-2 text-sm text-muted-foreground">
                  <li className="flex items-start gap-2">
                    <Check className="mt-0.5 h-4 w-4 shrink-0 text-primary" />
                    <span>
                      Ranked <code className="font-mono text-xs">results.csv</code>,{" "}
                      <code className="font-mono text-xs">results.md</code>, and{" "}
                      <code className="font-mono text-xs">log.md</code>
                    </span>
                  </li>
                  <li className="flex items-start gap-2">
                    <Check className="mt-0.5 h-4 w-4 shrink-0 text-primary" />
                    <span>Nothing from your run is ever published.</span>
                  </li>
                </ul>
              </div>

              <div className="rounded-lg border border-border bg-background p-6">
                <div className="flex items-center justify-between gap-2">
                  <div className="inline-flex items-center gap-2 text-sm font-semibold text-foreground">
                    <Sparkles className="h-4 w-4 text-primary" />
                    {BRAND_CONFIG.pricing.showcase.label}
                  </div>
                  <Badge variant="outline">
                    {BRAND_CONFIG.pricing.showcase.badge}
                  </Badge>
                </div>
                <div className="mt-4 flex items-baseline gap-2">
                  <span className="text-3xl font-semibold tracking-tight text-foreground">
                    {BRAND_CONFIG.pricing.showcase.priceFormatted}
                  </span>
                  <span className="text-sm text-muted-foreground">
                    per research run
                  </span>
                </div>
                <p className="mt-2 text-sm font-medium text-foreground">
                  {BRAND_CONFIG.pricing.showcase.description}
                </p>
                <p className="mt-3 rounded-md border border-border bg-surface p-3 text-xs leading-relaxed text-muted-foreground">
                  &ldquo;We know the difference isn&apos;t huge — it&apos;s just
                  $0.50. But choosing this option helps us build real examples
                  that show other businesses what {BRAND_CONFIG.name} can do. We
                  genuinely appreciate it.&rdquo;
                </p>
              </div>
            </div>
          </div>
        </section>

        {/* Bottom Waitlist CTA */}
        <section id="waitlist" className="bg-background py-16 sm:py-20">
          <div className="mx-auto max-w-3xl px-4 sm:px-6 lg:px-8">
            <div className="rounded-lg border border-border bg-surface p-6 shadow-card sm:p-10">
              <p className="text-xs font-semibold uppercase tracking-wider text-primary">
                Request early access
              </p>
              <h2 className="mt-2 text-2xl font-semibold tracking-tight text-foreground sm:text-3xl">
                Get notified when {BRAND_CONFIG.name} opens
              </h2>
              <p className="mt-2 text-sm leading-relaxed text-muted-foreground sm:text-base">
                Leave your email and we&apos;ll invite you as soon as public
                runs go live. No spam, no newsletter drip.
              </p>
              <div className="mt-6">
                <BetaWaitlistForm idPrefix="footer-beta" compact />
              </div>
            </div>
          </div>
        </section>
      </main>

      <footer className="border-t border-border bg-surface">
        <div className="mx-auto flex max-w-6xl flex-col items-start justify-between gap-4 px-4 py-8 text-xs text-muted-foreground sm:flex-row sm:items-center sm:px-6 lg:px-8">
          <BrandLogo href="/beta" />
          <p>
            &copy; {BRAND_CONFIG.copyrightYear} {BRAND_CONFIG.name}. Pay per
            research run. No subscription required.
          </p>
        </div>
      </footer>
    </div>
  );
}
