"use client";

import { useState } from "react";
import Link from "next/link";
import { ArrowRight, Check, Lock, Sparkles } from "lucide-react";
import { BRAND_CONFIG } from "@/config/brand";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { cn } from "@/lib/utils";
import type { PricingTier } from "@/types/research";

export function PricingSection() {
  const [selectedTier, setSelectedTier] = useState<PricingTier>("private");
  const [consentChecked, setConsentChecked] = useState(false);

  const canContinueShowcase = selectedTier === "showcase" && consentChecked;
  const href =
    selectedTier === "showcase" && consentChecked
      ? "/app/new?tier=showcase&consent=1"
      : "/app/new?tier=private";

  return (
    <section
      id="pricing"
      className="border-b border-border bg-surface py-16 sm:py-20"
    >
      <div className="mx-auto max-w-6xl px-4 sm:px-6 lg:px-8">
        <div className="max-w-2xl">
          <p className="text-xs font-semibold uppercase tracking-wider text-primary">
            Pricing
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
          {/* Option 1: Private results ($2.99) */}
          <div
            role="button"
            tabIndex={0}
            aria-pressed={selectedTier === "private"}
            onClick={() => setSelectedTier("private")}
            onKeyDown={(e) => {
              if (e.key === "Enter" || e.key === " ") {
                e.preventDefault();
                setSelectedTier("private");
              }
            }}
            className={cn(
              "flex cursor-pointer flex-col justify-between rounded-lg border p-6 transition-all focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
              selectedTier === "private"
                ? "border-primary bg-primary-soft/25 ring-1 ring-primary"
                : "border-border bg-background hover:border-[#CFD6D1]"
            )}
          >
            <div>
              <div className="flex items-center justify-between gap-2">
                <div className="inline-flex items-center gap-2 text-sm font-semibold text-foreground">
                  <Lock className="h-4 w-4 text-primary" />
                  {BRAND_CONFIG.pricing.private.label}
                </div>
                <Badge
                  variant={selectedTier === "private" ? "default" : "outline"}
                >
                  {selectedTier === "private" ? "Selected" : "Default"}
                </Badge>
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

              <ul className="mt-5 space-y-2.5 text-sm text-muted-foreground">
                <li className="flex items-start gap-2">
                  <Check className="mt-0.5 h-4 w-4 shrink-0 text-primary" />
                  <span>
                    Complete research run: <code className="font-mono text-xs">results.csv</code>,{" "}
                    <code className="font-mono text-xs">results.md</code>, and{" "}
                    <code className="font-mono text-xs">log.md</code>
                  </span>
                </li>
                <li className="flex items-start gap-2">
                  <Check className="mt-0.5 h-4 w-4 shrink-0 text-primary" />
                  <span>
                    Nothing from your run is ever published or showcased.
                  </span>
                </li>
              </ul>
            </div>
          </div>

          {/* Option 2: Help us grow ($2.49) */}
          <div
            role="button"
            tabIndex={0}
            aria-pressed={selectedTier === "showcase"}
            onClick={() => setSelectedTier("showcase")}
            onKeyDown={(e) => {
              if (e.key === "Enter" || e.key === " ") {
                e.preventDefault();
                setSelectedTier("showcase");
              }
            }}
            className={cn(
              "flex cursor-pointer flex-col justify-between rounded-lg border p-6 transition-all focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
              selectedTier === "showcase"
                ? "border-primary bg-primary-soft/25 ring-1 ring-primary"
                : "border-border bg-background hover:border-[#CFD6D1]"
            )}
          >
            <div>
              <div className="flex items-center justify-between gap-2">
                <div className="inline-flex items-center gap-2 text-sm font-semibold text-foreground">
                  <Sparkles className="h-4 w-4 text-primary" />
                  {BRAND_CONFIG.pricing.showcase.label}
                </div>
                <Badge
                  variant={selectedTier === "showcase" ? "default" : "outline"}
                >
                  {selectedTier === "showcase"
                    ? "Selected"
                    : BRAND_CONFIG.pricing.showcase.badge}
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
                $0.50. But choosing this option helps us build real examples that
                show other businesses what {BRAND_CONFIG.name} can do. We
                genuinely appreciate it.&rdquo;
              </p>

              {/* Explicit unchecked consent requirement */}
              <div
                onClick={(e) => e.stopPropagation()}
                className="mt-4 flex items-start gap-2.5 rounded-md border border-border bg-surface p-3"
              >
                <Checkbox
                  id="landing-showcase-consent"
                  checked={consentChecked}
                  onCheckedChange={(val) => {
                    const checked = Boolean(val);
                    setConsentChecked(checked);
                    if (checked) {
                      setSelectedTier("showcase");
                    }
                  }}
                  className="mt-0.5"
                />
                <label
                  htmlFor="landing-showcase-consent"
                  className="cursor-pointer text-xs leading-relaxed text-foreground"
                >
                  I explicitly allow {BRAND_CONFIG.name} to publish a sanitized,
                  anonymized summary or redacted example from this run.
                  Usernames, direct Reddit URLs, raw inputs, and personal
                  identifiers are never published.
                </label>
              </div>
            </div>
          </div>
        </div>

        <div className="mt-6 flex flex-col items-start justify-between gap-4 rounded-lg border border-border bg-background px-5 py-4 sm:flex-row sm:items-center">
          <p className="text-sm text-muted-foreground">
            {selectedTier === "showcase" ? (
              consentChecked ? (
                <span>
                  Selected:{" "}
                  <strong className="text-foreground">
                    Help us grow ({BRAND_CONFIG.pricing.showcase.priceFormatted})
                  </strong>{" "}
                  with explicit anonymized showcase consent.
                </span>
              ) : (
                <span>
                  Check the consent box above to continue with the{" "}
                  <strong className="text-foreground">$2.49</strong> option, or
                  keep{" "}
                  <strong className="text-foreground">$2.99 Private</strong>.
                </span>
              )
            ) : (
              <span>
                Selected:{" "}
                <strong className="text-foreground">
                  Private results ({BRAND_CONFIG.pricing.private.priceFormatted})
                </strong>
                . Your research stays completely private.
              </span>
            )}
          </p>
          <Button
            asChild
            disabled={selectedTier === "showcase" && !canContinueShowcase}
          >
            <Link
              href={href}
              aria-disabled={selectedTier === "showcase" && !canContinueShowcase}
              className={cn(
                selectedTier === "showcase" &&
                  !canContinueShowcase &&
                  "pointer-events-none opacity-50"
              )}
            >
              Start research run —{" "}
              {selectedTier === "showcase" && canContinueShowcase
                ? BRAND_CONFIG.pricing.showcase.priceFormatted
                : BRAND_CONFIG.pricing.private.priceFormatted}
              <ArrowRight className="h-4 w-4" />
            </Link>
          </Button>
        </div>
      </div>
    </section>
  );
}
