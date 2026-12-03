"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { LayoutGrid, Plus, ExternalLink, Info } from "lucide-react";
import { BRAND_CONFIG } from "@/config/brand";
import { BrandLogo } from "@/components/navigation/brand-logo";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();

  return (
    <div className="flex min-h-screen flex-col bg-background">
      <header className="sticky top-0 z-40 border-b border-border bg-surface/95 backdrop-blur-sm">
        <div className="mx-auto flex h-14 max-w-6xl items-center justify-between gap-4 px-4 sm:px-6 lg:px-8">
          <div className="flex items-center gap-6">
            <BrandLogo href="/app" />
            <nav
              aria-label="Application navigation"
              className="hidden items-center gap-1 sm:flex"
            >
              <Link
                href="/app"
                className={cn(
                  "inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-sm font-medium transition-colors",
                  pathname === "/app"
                    ? "bg-surface-subtle text-foreground"
                    : "text-muted-foreground hover:bg-surface-subtle/60 hover:text-foreground"
                )}
              >
                <LayoutGrid className="h-3.5 w-3.5" />
                Dashboard
              </Link>
              <Link
                href="/app/new"
                className={cn(
                  "inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-sm font-medium transition-colors",
                  pathname === "/app/new"
                    ? "bg-surface-subtle text-foreground"
                    : "text-muted-foreground hover:bg-surface-subtle/60 hover:text-foreground"
                )}
              >
                <Plus className="h-3.5 w-3.5" />
                New research
              </Link>
            </nav>
          </div>

          <div className="flex items-center gap-2.5">
            {BRAND_CONFIG.isDemoMode && (
              <Badge
                variant="outline"
                className="hidden items-center gap-1.5 border-amber-200 bg-warning-soft/70 text-warning-foreground sm:inline-flex"
              >
                <Info className="h-3 w-3" />
                Demo mode
              </Badge>
            )}
            <Button variant="ghost" size="sm" asChild className="hidden sm:inline-flex">
              <Link href="/">
                Overview
                <ExternalLink className="h-3 w-3" />
              </Link>
            </Button>
            <Button size="sm" asChild>
              <Link href="/app/new">
                <Plus className="h-3.5 w-3.5" />
                <span className="hidden xs:inline">New run</span>
                <span className="xs:hidden">New</span>
              </Link>
            </Button>
          </div>
        </div>
      </header>

      <main className="mx-auto w-full max-w-6xl flex-1 px-4 py-8 sm:px-6 lg:px-8">
        {children}
      </main>
    </div>
  );
}
