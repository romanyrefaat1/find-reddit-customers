import Link from "next/link";
import { BRAND_CONFIG } from "@/config/brand";
import { BrandLogo } from "./brand-logo";

export function SiteFooter() {
  return (
    <footer className="border-t border-border bg-surface">
      <div className="mx-auto max-w-6xl px-4 py-12 sm:px-6 lg:px-8">
        <div className="flex flex-col justify-between gap-8 md:flex-row md:items-start">
          <div className="max-w-sm space-y-3">
            <BrandLogo />
            <p className="text-sm leading-relaxed text-muted-foreground">
              {BRAND_CONFIG.tagline} Built for founders and operators who want
              ranked buyer opportunities rather than noisy analytics.
            </p>
          </div>

          <div className="grid grid-cols-2 gap-8 sm:grid-cols-3">
            <div className="space-y-2.5">
              <p className="text-xs font-semibold uppercase tracking-wider text-foreground">
                Product
              </p>
              <ul className="space-y-2 text-sm text-muted-foreground">
                <li>
                  <Link
                    href="/#how-it-works"
                    className="transition-colors hover:text-foreground"
                  >
                    How it works
                  </Link>
                </li>
                <li>
                  <Link
                    href="/#sample-results"
                    className="transition-colors hover:text-foreground"
                  >
                    Sample results
                  </Link>
                </li>
                <li>
                  <Link
                    href="/app"
                    className="transition-colors hover:text-foreground"
                  >
                    Workspace
                  </Link>
                </li>
                <li>
                  <Link
                    href="/app/new"
                    className="transition-colors hover:text-foreground"
                  >
                    Start a run
                  </Link>
                </li>
              </ul>
            </div>

            <div className="space-y-2.5">
              <p className="text-xs font-semibold uppercase tracking-wider text-foreground">
                Pricing
              </p>
              <ul className="space-y-2 text-sm text-muted-foreground">
                <li>
                  <Link
                    href="/#pricing"
                    className="transition-colors hover:text-foreground"
                  >
                    Per-run pricing
                  </Link>
                </li>
                <li>
                  <Link
                    href="/#faq"
                    className="transition-colors hover:text-foreground"
                  >
                    FAQ
                  </Link>
                </li>
              </ul>
            </div>

            <div className="space-y-2.5">
              <p className="text-xs font-semibold uppercase tracking-wider text-foreground">
                Legal
              </p>
              <ul className="space-y-2 text-sm text-muted-foreground">
                <li>
                  <Link
                    href="/privacy"
                    className="transition-colors hover:text-foreground"
                  >
                    Privacy policy
                  </Link>
                </li>
                <li>
                  <Link
                    href="/terms"
                    className="transition-colors hover:text-foreground"
                  >
                    Terms of service
                  </Link>
                </li>
              </ul>
            </div>
          </div>
        </div>

        <div className="mt-10 flex flex-col items-start justify-between gap-2 border-t border-border pt-6 text-xs text-muted-foreground sm:flex-row sm:items-center">
          <p>
            &copy; {BRAND_CONFIG.copyrightYear} {BRAND_CONFIG.name}. All rights
            reserved.
          </p>
          <p>Pay per research run. No subscription required.</p>
        </div>
      </div>
    </footer>
  );
}
