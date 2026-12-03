"use client";

import { AlertTriangle, CheckCircle2, CreditCard, ShieldAlert } from "lucide-react";
import { BRAND_CONFIG } from "@/config/brand";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import type { PricingTier } from "@/types/research";

interface DemoCheckoutPanelProps {
  runId: string;
  websiteUrl: string;
  pricingTier: PricingTier;
  onConfirmDemoPayment: () => void;
  onFailDemoPayment: () => void;
}

export function DemoCheckoutPanel({
  runId,
  websiteUrl,
  pricingTier,
  onConfirmDemoPayment,
  onFailDemoPayment,
}: DemoCheckoutPanelProps) {
  const priceLabel =
    pricingTier === "showcase"
      ? BRAND_CONFIG.pricing.showcase.priceFormatted
      : BRAND_CONFIG.pricing.private.priceFormatted;

  return (
    <Card className="border-amber-200 bg-surface shadow-card">
      <CardHeader className="border-b border-border bg-warning-soft/50">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <CardTitle className="flex items-center gap-2 text-base">
            <CreditCard className="h-4 w-4 text-warning" />
            Simulated Checkout (Demo Mode)
          </CardTitle>
          <Badge variant="warning">Not a real payment</Badge>
        </div>
      </CardHeader>
      <CardContent className="space-y-5 pt-5">
        <Alert variant="warning">
          <ShieldAlert className="h-4 w-4" />
          <AlertTitle>Demo checkout environment</AlertTitle>
          <AlertDescription>
            Dodo Payments credentials are not active in demo mode. Confirming
            below simulates a server-verified payment so you can explore the
            agent execution and results workspace without being charged.
          </AlertDescription>
        </Alert>

        <div className="grid gap-3 rounded-md border border-border bg-background p-4 text-sm sm:grid-cols-3">
          <div>
            <p className="text-xs text-muted-foreground">Run ID</p>
            <p className="mt-0.5 font-mono text-xs font-medium text-foreground">
              {runId}
            </p>
          </div>
          <div>
            <p className="text-xs text-muted-foreground">Website</p>
            <p className="mt-0.5 truncate font-medium text-foreground">
              {websiteUrl}
            </p>
          </div>
          <div>
            <p className="text-xs text-muted-foreground">Selected plan</p>
            <p className="mt-0.5 font-semibold text-foreground">
              {priceLabel} (
              {pricingTier === "showcase" ? "Anonymized showcase" : "Private"})
            </p>
          </div>
        </div>

        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-end">
          <Button variant="outline" onClick={onFailDemoPayment}>
            <AlertTriangle className="h-4 w-4 text-destructive" />
            Simulate payment failure
          </Button>
          <Button onClick={onConfirmDemoPayment}>
            <CheckCircle2 className="h-4 w-4" />
            Simulate payment confirmation ({priceLabel})
          </Button>
        </div>
      </CardContent>
    </Card>
  );
}
