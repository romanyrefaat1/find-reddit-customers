import Link from "next/link";
import { ArrowLeft } from "lucide-react";
import { SiteFooter } from "@/components/navigation/site-footer";
import { SiteNavbar } from "@/components/navigation/site-navbar";
import { Button } from "@/components/ui/button";
import { BRAND_CONFIG } from "@/config/brand";

export default function TermsPage() {
  return (
    <div className="flex min-h-screen flex-col bg-background">
      <SiteNavbar />
      <main className="mx-auto w-full max-w-3xl flex-1 px-4 py-12 sm:px-6 lg:px-8">
        <Button variant="ghost" size="sm" asChild className="mb-6 -ml-2">
          <Link href="/">
            <ArrowLeft className="h-4 w-4" />
            Back to home
          </Link>
        </Button>

        <h1 className="text-2xl font-semibold tracking-tight text-foreground sm:text-3xl">
          Terms of Service
        </h1>
        <p className="mt-2 text-sm text-muted-foreground">
          {BRAND_CONFIG.name} — Pay-per-run service terms
        </p>

        <div className="mt-8 space-y-6 rounded-lg border border-border bg-surface p-6 text-sm leading-relaxed text-muted-foreground sm:p-8">
          <section className="space-y-2">
            <h2 className="text-base font-semibold text-foreground">
              1. Nature of research deliverables
            </h2>
            <p>
              {BRAND_CONFIG.name} provides automated customer discovery research
              from publicly accessible Reddit discussions. Ranked prospects are
              potential leads for manual review—not guaranteed buyers—and runs
              do not claim to index every conversation on Reddit.
            </p>
          </section>

          <section className="space-y-2">
            <h2 className="text-base font-semibold text-foreground">
              2. Responsible outreach
            </h2>
            <p>
              You are responsible for ensuring any outreach you conduct complies
              with Reddit&apos;s user agreement, subreddit rules, and applicable
              anti-spam laws.
            </p>
          </section>

          <section className="space-y-2">
            <h2 className="text-base font-semibold text-foreground">
              3. Per-run billing
            </h2>
            <p>
              Each research run is billed individually ($2.99 private or $2.49
              with explicit anonymized showcase consent) with no recurring
              subscription.
            </p>
          </section>
        </div>
      </main>
      <SiteFooter />
    </div>
  );
}
