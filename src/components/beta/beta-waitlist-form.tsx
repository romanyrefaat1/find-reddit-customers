"use client";

import { useState } from "react";
import { AlertCircle, ArrowRight, CheckCircle2, Loader2, Mail } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { cn } from "@/lib/utils";

interface BetaWaitlistFormProps {
  idPrefix?: string;
  compact?: boolean;
}

const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/;

export function BetaWaitlistForm({
  idPrefix = "beta",
  compact = false,
}: BetaWaitlistFormProps) {
  const [email, setEmail] = useState("");
  const [website, setWebsite] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [submittedEmail, setSubmittedEmail] = useState<string | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (submitting) return;

    const trimmed = email.trim();
    if (!trimmed || !EMAIL_RE.test(trimmed)) {
      setError("Please enter a valid work or personal email address.");
      return;
    }

    setError(null);
    setSubmitting(true);
    try {
      const res = await fetch("/api/beta", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          email: trimmed,
          website: website.trim() || undefined,
        }),
      });
      const payload = (await res.json()) as {
        ok: boolean;
        email?: string;
        error?: string;
      };

      if (!res.ok || !payload.ok) {
        setError(payload.error || "Unable to join the waitlist right now.");
        setSubmitting(false);
        return;
      }

      setSubmittedEmail(payload.email || trimmed);
    } catch {
      setError("Network error while submitting. Please try again.");
    } finally {
      setSubmitting(false);
    }
  };

  if (submittedEmail) {
    return (
      <div
        role="status"
        className="rounded-lg border border-primary/25 bg-primary-soft/50 p-4 text-sm text-foreground"
      >
        <div className="flex items-start gap-2.5">
          <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-primary" />
          <div className="space-y-1">
            <p className="font-semibold text-foreground">
              You&apos;re on the beta list.
            </p>
            <p className="text-xs leading-relaxed text-muted-foreground">
              We&apos;ve recorded{" "}
              <span className="font-medium text-foreground">
                {submittedEmail}
              </span>{" "}
              and will reach out as soon as early-access spots open.
            </p>
          </div>
        </div>
      </div>
    );
  }

  return (
    <form onSubmit={handleSubmit} noValidate className="space-y-2.5">
      <div
        className={cn(
          "flex flex-col gap-2.5",
          compact ? "sm:flex-row sm:items-center" : "sm:flex-row sm:items-center"
        )}
      >
        <div className="relative flex-1">
          <Mail className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
          <Input
            id={`${idPrefix}-email`}
            type="email"
            inputMode="email"
            autoComplete="email"
            placeholder="you@company.com"
            aria-label="Email address for beta access"
            aria-invalid={Boolean(error)}
            value={email}
            onChange={(e) => {
              setEmail(e.target.value);
              if (error) setError(null);
            }}
            className={cn(
              "h-11 bg-surface pl-10",
              error &&
                "border-destructive focus-visible:border-destructive focus-visible:ring-destructive/20"
            )}
          />
        </div>

        {!compact && (
          <div className="sm:w-48">
            <Input
              id={`${idPrefix}-website`}
              type="text"
              placeholder="yourproduct.com (optional)"
              aria-label="Your website (optional)"
              value={website}
              onChange={(e) => setWebsite(e.target.value)}
              className="h-11 bg-surface"
            />
          </div>
        )}

        <Button
          type="submit"
          size="lg"
          disabled={submitting}
          className="h-11 shrink-0 px-5"
        >
          {submitting ? (
            <>
              <Loader2 className="h-4 w-4 animate-spin" />
              Joining...
            </>
          ) : (
            <>
              Request beta access
              <ArrowRight className="h-4 w-4" />
            </>
          )}
        </Button>
      </div>

      {error && (
        <p
          role="alert"
          className="flex items-center gap-1.5 text-xs font-medium text-destructive"
        >
          <AlertCircle className="h-3.5 w-3.5 shrink-0" />
          {error}
        </p>
      )}
    </form>
  );
}
