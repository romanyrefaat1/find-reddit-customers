"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import {
  AlertCircle,
  ArrowLeft,
  ArrowRight,
  Check,
  ChevronDown,
  Loader2,
  Lock,
  Sparkles,
} from "lucide-react";
import { toast } from "sonner";
import { useDemoRuns } from "@/components/providers/demo-runs-provider";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import {
  Collapsible,
  CollapsibleContent,
  CollapsibleTrigger,
} from "@/components/ui/collapsible";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { BRAND_CONFIG } from "@/config/brand";
import { cn, validateAndNormalizeWebsiteUrl } from "@/lib/utils";
import type { CheckoutSessionResponse } from "@/types/payment";
import type { PricingTier } from "@/types/research";

const MAX_AUDIENCE_CHARS = 1200;

export function NewResearchForm() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const { createDemoRun } = useDemoRuns();

  const paymentsEnabled = BRAND_CONFIG.paymentsEnabled;

  const initialTier: PricingTier =
    searchParams.get("tier") === "showcase" &&
    searchParams.get("consent") === "1"
      ? "showcase"
      : "private";

  const [websiteInput, setWebsiteInput] = useState("");
  const [websiteError, setWebsiteError] = useState<string | null>(null);
  const [normalizedPreview, setNormalizedPreview] = useState<string | null>(null);

  const [targetAudience, setTargetAudience] = useState("");
  const [audienceError, setAudienceError] = useState<string | null>(null);

  const [advancedOpen, setAdvancedOpen] = useState(false);
  const [optionalNotes, setOptionalNotes] = useState("");

  const [pricingTier, setPricingTier] = useState<PricingTier>(initialTier);
  const [showcaseConsent, setShowcaseConsent] = useState(
    initialTier === "showcase"
  );
  const [consentError, setConsentError] = useState<string | null>(null);

  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState<string | null>(null);

  const textareaRef = useRef<HTMLTextAreaElement | null>(null);

  // Auto-expand textarea naturally as the user types
  useEffect(() => {
    const el = textareaRef.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.max(128, Math.min(el.scrollHeight, 320))}px`;
  }, [targetAudience]);

  const handleWebsiteBlur = () => {
    if (!websiteInput.trim()) {
      setNormalizedPreview(null);
      return;
    }
    const result = validateAndNormalizeWebsiteUrl(websiteInput);
    if (result.valid) {
      setWebsiteError(null);
      setWebsiteInput(result.normalized);
      setNormalizedPreview(result.normalized);
    } else {
      setNormalizedPreview(null);
      setWebsiteError(result.error || "Please enter a valid website URL.");
    }
  };

  const selectedPriceLabel =
    pricingTier === "showcase"
      ? BRAND_CONFIG.pricing.showcase.priceFormatted
      : BRAND_CONFIG.pricing.private.priceFormatted;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (submitting) return;

    setSubmitError(null);

    const urlCheck = validateAndNormalizeWebsiteUrl(websiteInput);
    let hasError = false;

    if (!urlCheck.valid) {
      setWebsiteError(urlCheck.error || "Please enter a valid website URL.");
      hasError = true;
    } else {
      setWebsiteError(null);
      setWebsiteInput(urlCheck.normalized);
    }

    const trimmedAudience = targetAudience.trim();
    if (trimmedAudience.length < 15) {
      setAudienceError(
        "Please describe your target audience in at least 15 characters so the agent has enough context."
      );
      hasError = true;
    } else if (trimmedAudience.length > MAX_AUDIENCE_CHARS) {
      setAudienceError(
        `Please keep your description under ${MAX_AUDIENCE_CHARS} characters.`
      );
      hasError = true;
    } else {
      setAudienceError(null);
    }

    if (paymentsEnabled && pricingTier === "showcase" && !showcaseConsent) {
      setConsentError(
        "Check the consent box to use the $2.49 anonymized showcase option, or choose $2.99 Private."
      );
      hasError = true;
    } else {
      setConsentError(null);
    }

    if (hasError) return;

    setSubmitting(true);
    try {
      const response = await fetch("/api/checkout", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          websiteUrl: urlCheck.normalized,
          targetAudience: trimmedAudience,
          pricingTier: paymentsEnabled ? pricingTier : "private",
          showcaseConsentGranted:
            paymentsEnabled && pricingTier === "showcase" && showcaseConsent,
          notes: optionalNotes.trim() || undefined,
        }),
      });

      const payload = (await response.json()) as {
        ok: boolean;
        data?: CheckoutSessionResponse;
        error?: string;
      };

      if (!response.ok || !payload.ok || !payload.data) {
        setSubmitError(
          payload.error || "Unable to start research run. Please try again."
        );
        setSubmitting(false);
        return;
      }

      const session = payload.data;
      if (session.isDemo) {
        createDemoRun(
          session.runId,
          {
            websiteUrl: urlCheck.normalized,
            targetAudience: trimmedAudience,
            pricingTier: paymentsEnabled ? pricingTier : "private",
            showcaseConsentGranted:
              paymentsEnabled && pricingTier === "showcase" && showcaseConsent,
            notes: optionalNotes.trim() || undefined,
          },
          session.paymentsDisabled ? "payment_confirmed" : "waiting_for_payment"
        );
        if (session.paymentsDisabled) {
          toast.success("Research run started", {
            description: "Payments are disabled; starting demo agent run.",
          });
        } else {
          toast.info("Demo checkout ready", {
            description:
              "Simulating checkout in demo mode—no real charge will be made.",
          });
        }
        router.push(session.checkoutUrl);
        return;
      }

      // If payments are disabled on a live backend, go straight to the run page
      if (session.paymentsDisabled || session.provider === "bypass") {
        router.push(session.checkoutUrl);
        return;
      }

      // Production Dodo hosted checkout redirect
      window.location.href = session.checkoutUrl;
    } catch {
      setSubmitError(
        "A network error occurred while starting your run. Your inputs have been preserved."
      );
      setSubmitting(false);
    }
  };

  return (
    <div className="mx-auto max-w-2xl space-y-6">
      <div>
        <Button variant="ghost" size="sm" asChild className="-ml-2 mb-3">
          <Link href="/app">
            <ArrowLeft className="h-4 w-4" />
            Back to dashboard
          </Link>
        </Button>
        <h1 className="text-2xl font-semibold tracking-tight text-foreground sm:text-3xl">
          Start a new research run
        </h1>
        <p className="mt-2 text-sm text-muted-foreground sm:text-base">
          Provide your website and target audience. Our agent will discover
          relevant Reddit conversations and rank the strongest prospects.
        </p>
      </div>

      <form onSubmit={handleSubmit} noValidate className="space-y-6">
        <Card>
          <CardContent className="space-y-6 pt-6">
            {/* Field 1: Website URL */}
            <div className="space-y-2">
              <label
                htmlFor="website-url"
                className="block text-sm font-medium text-foreground"
              >
                What&apos;s your website?
              </label>
              <Input
                id="website-url"
                name="websiteUrl"
                type="url"
                inputMode="url"
                autoComplete="url"
                placeholder="https://yourwebsite.com"
                value={websiteInput}
                onChange={(e) => {
                  setWebsiteInput(e.target.value);
                  if (websiteError) setWebsiteError(null);
                }}
                onBlur={handleWebsiteBlur}
                aria-invalid={Boolean(websiteError)}
                aria-describedby={
                  websiteError ? "website-url-error" : "website-url-help"
                }
                className={cn(
                  websiteError &&
                    "border-destructive focus-visible:border-destructive focus-visible:ring-destructive/20"
                )}
              />
              {websiteError ? (
                <p
                  id="website-url-error"
                  role="alert"
                  className="flex items-center gap-1.5 text-xs font-medium text-destructive"
                >
                  <AlertCircle className="h-3.5 w-3.5 shrink-0" />
                  {websiteError}
                </p>
              ) : (
                <p
                  id="website-url-help"
                  className="text-xs text-muted-foreground"
                >
                  We&apos;ll use your website to understand what you offer.
                  {normalizedPreview && (
                    <span className="ml-1.5 font-mono text-primary">
                      Normalized: {normalizedPreview}
                    </span>
                  )}
                </p>
              )}
            </div>

            {/* Field 2: Target audience */}
            <div className="space-y-2">
              <div className="flex items-center justify-between">
                <label
                  htmlFor="target-audience"
                  className="block text-sm font-medium text-foreground"
                >
                  Who are you trying to reach?
                </label>
                <span
                  className={cn(
                    "font-mono text-xs",
                    targetAudience.length > MAX_AUDIENCE_CHARS
                      ? "text-destructive font-medium"
                      : "text-muted-foreground"
                  )}
                >
                  {targetAudience.length} / {MAX_AUDIENCE_CHARS}
                </span>
              </div>
              <Textarea
                ref={textareaRef}
                id="target-audience"
                name="targetAudience"
                placeholder="Describe the people or businesses that would benefit most from your product. For example: SaaS founders struggling with customer retention, independent e-commerce store owners, or developers searching for better automation tools."
                value={targetAudience}
                onChange={(e) => {
                  setTargetAudience(e.target.value);
                  if (audienceError) setAudienceError(null);
                }}
                aria-invalid={Boolean(audienceError)}
                aria-describedby={
                  audienceError ? "audience-error" : "audience-help"
                }
                className={cn(
                  "resize-none",
                  audienceError &&
                    "border-destructive focus-visible:border-destructive focus-visible:ring-destructive/20"
                )}
              />
              {audienceError ? (
                <p
                  id="audience-error"
                  role="alert"
                  className="flex items-center gap-1.5 text-xs font-medium text-destructive"
                >
                  <AlertCircle className="h-3.5 w-3.5 shrink-0" />
                  {audienceError}
                </p>
              ) : (
                <p id="audience-help" className="text-xs text-muted-foreground">
                  Include their role, pain points, or tools they currently
                  complain about.
                </p>
              )}
            </div>

            {/* Optional collapsible settings */}
            <Collapsible open={advancedOpen} onOpenChange={setAdvancedOpen}>
              <CollapsibleTrigger asChild>
                <button
                  type="button"
                  className="inline-flex items-center gap-1.5 text-xs font-medium text-muted-foreground transition-colors hover:text-foreground"
                >
                  <ChevronDown
                    className={cn(
                      "h-3.5 w-3.5 transition-transform",
                      advancedOpen && "rotate-180"
                    )}
                  />
                  Optional context (subreddits or exclusions)
                </button>
              </CollapsibleTrigger>
              <CollapsibleContent className="mt-3 space-y-2">
                <label
                  htmlFor="optional-notes"
                  className="block text-xs font-medium text-foreground"
                >
                  Additional guidance (optional)
                </label>
                <Input
                  id="optional-notes"
                  placeholder="e.g., Focus on r/saas, r/startups; exclude enterprise RFPs"
                  value={optionalNotes}
                  onChange={(e) => setOptionalNotes(e.target.value)}
                />
              </CollapsibleContent>
            </Collapsible>
          </CardContent>
        </Card>

        {/* Pricing selector (shown only when Dodo Payments is enabled) */}
        {paymentsEnabled && (
          <div className="space-y-3">
            <p className="text-sm font-medium text-foreground">
              Choose privacy &amp; pricing for this run
            </p>

            <div className="grid gap-3 sm:grid-cols-2">
              <div
                role="button"
                tabIndex={0}
                aria-pressed={pricingTier === "private"}
                onClick={() => {
                  setPricingTier("private");
                  setConsentError(null);
                }}
                onKeyDown={(e) => {
                  if (e.key === "Enter" || e.key === " ") {
                    e.preventDefault();
                    setPricingTier("private");
                    setConsentError(null);
                  }
                }}
                className={cn(
                  "cursor-pointer rounded-lg border p-4 transition-all focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
                  pricingTier === "private"
                    ? "border-primary bg-primary-soft/25 ring-1 ring-primary"
                    : "border-border bg-surface hover:border-[#CFD6D1]"
                )}
              >
                <div className="flex items-center justify-between">
                  <span className="inline-flex items-center gap-1.5 text-sm font-semibold text-foreground">
                    <Lock className="h-3.5 w-3.5 text-primary" />
                    {BRAND_CONFIG.pricing.private.priceFormatted}
                  </span>
                  {pricingTier === "private" && (
                    <Badge variant="default" className="text-[11px]">
                      <Check className="h-3 w-3" />
                      Selected
                    </Badge>
                  )}
                </div>
                <p className="mt-1.5 text-sm font-medium text-foreground">
                  {BRAND_CONFIG.pricing.private.shortLabel}
                </p>
                <p className="mt-1 text-xs text-muted-foreground">
                  Your website, audience, and results remain private.
                </p>
              </div>

              <div
                role="button"
                tabIndex={0}
                aria-pressed={pricingTier === "showcase"}
                onClick={() => setPricingTier("showcase")}
                onKeyDown={(e) => {
                  if (e.key === "Enter" || e.key === " ") {
                    e.preventDefault();
                    setPricingTier("showcase");
                  }
                }}
                className={cn(
                  "cursor-pointer rounded-lg border p-4 transition-all focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
                  pricingTier === "showcase"
                    ? "border-primary bg-primary-soft/25 ring-1 ring-primary"
                    : "border-border bg-surface hover:border-[#CFD6D1]"
                )}
              >
                <div className="flex items-center justify-between">
                  <span className="inline-flex items-center gap-1.5 text-sm font-semibold text-foreground">
                    <Sparkles className="h-3.5 w-3.5 text-primary" />
                    {BRAND_CONFIG.pricing.showcase.priceFormatted}
                  </span>
                  <Badge
                    variant={pricingTier === "showcase" ? "default" : "outline"}
                    className="text-[11px]"
                  >
                    {pricingTier === "showcase" ? "Selected" : "Save $0.50"}
                  </Badge>
                </div>
                <p className="mt-1.5 text-sm font-medium text-foreground">
                  {BRAND_CONFIG.pricing.showcase.shortLabel}
                </p>
                <p className="mt-1 text-xs text-muted-foreground">
                  Same research depth. Allows sanitized, anonymized examples on
                  our landing page.
                </p>
              </div>
            </div>

            {pricingTier === "showcase" && (
              <div className="space-y-2 rounded-lg border border-border bg-surface p-4">
                <div className="flex items-start gap-2.5">
                  <Checkbox
                    id="form-showcase-consent"
                    checked={showcaseConsent}
                    onCheckedChange={(val) => {
                      setShowcaseConsent(Boolean(val));
                      if (val) setConsentError(null);
                    }}
                    className="mt-0.5"
                  />
                  <label
                    htmlFor="form-showcase-consent"
                    className="cursor-pointer text-xs leading-relaxed text-foreground"
                  >
                    {BRAND_CONFIG.pricing.showcase.consentLabel} Usernames,
                    direct Reddit URLs, and personal identifiers are never
                    published.
                  </label>
                </div>
                {consentError && (
                  <p
                    role="alert"
                    className="flex items-center gap-1.5 text-xs font-medium text-destructive"
                  >
                    <AlertCircle className="h-3.5 w-3.5 shrink-0" />
                    {consentError}
                  </p>
                )}
              </div>
            )}
          </div>
        )}

        {submitError && (
          <Alert variant="destructive">
            <AlertCircle className="h-4 w-4" />
            <AlertDescription>{submitError}</AlertDescription>
          </Alert>
        )}

        <div className="flex flex-col-reverse items-stretch justify-between gap-3 sm:flex-row sm:items-center">
          <p className="text-xs text-muted-foreground">
            {!paymentsEnabled
              ? "Checkout is disabled; your research run will start immediately."
              : BRAND_CONFIG.isDemoMode
              ? "Demo mode: opens simulated checkout—no real payment."
              : "You will be redirected to Dodo Payments hosted checkout."}
          </p>
          <Button
            type="submit"
            size="lg"
            disabled={submitting}
            className="min-w-[240px]"
          >
            {submitting ? (
              <>
                <Loader2 className="h-4 w-4 animate-spin" />
                {paymentsEnabled ? "Preparing checkout..." : "Starting run..."}
              </>
            ) : (
              <>
                {paymentsEnabled
                  ? `Continue to checkout — ${selectedPriceLabel}`
                  : "Start research run"}
                <ArrowRight className="h-4 w-4" />
              </>
            )}
          </Button>
        </div>
      </form>
    </div>
  );
}
