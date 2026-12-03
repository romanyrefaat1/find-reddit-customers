import Link from "next/link";
import { ArrowLeft } from "lucide-react";
import { SiteFooter } from "@/components/navigation/site-footer";
import { SiteNavbar } from "@/components/navigation/site-navbar";
import { Button } from "@/components/ui/button";
import { BRAND_CONFIG } from "@/config/brand";

export default function PrivacyPage() {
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
          Privacy Policy
        </h1>
        <p className="mt-2 text-sm text-muted-foreground">
          {BRAND_CONFIG.name} — Data handling &amp; showcase consent policy
        </p>

        <div className="mt-8 space-y-6 rounded-lg border border-border bg-surface p-6 text-sm leading-relaxed text-muted-foreground sm:p-8">
          <section className="space-y-2">
            <h2 className="text-base font-semibold text-foreground">
              1. Private research runs ($2.99)
            </h2>
            <p>
              When you choose the $2.99 Private Results option, your submitted
              website URL, target audience description, and generated prospect
              deliverables remain private and are never published or used in
              public showcase examples.
            </p>
          </section>

          <section className="space-y-2">
            <h2 className="text-base font-semibold text-foreground">
              2. Anonymized showcase option ($2.49)
            </h2>
            <p>
              Selecting the $2.49 option requires an explicit, unchecked consent
              confirmation. Even when consent is granted, {BRAND_CONFIG.name}{" "}
              only publishes sanitized, anonymized summaries or redacted
              examples. We never publish Reddit usernames, personal identifiers,
              direct Reddit URLs, raw customer inputs, or sensitive details.
            </p>
          </section>

          <section className="space-y-2">
            <h2 className="text-base font-semibold text-foreground">
              3. Payment processing
            </h2>
            <p>
              Payments are processed server-side via Dodo Payments.{" "}
              {BRAND_CONFIG.name} does not store raw payment card details.
            </p>
          </section>
        </div>
      </main>
      <SiteFooter />
    </div>
  );
}
