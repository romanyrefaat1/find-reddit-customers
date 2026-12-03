import type { PricingTier } from "./research";

export type PaymentStatus =
  | "pending"
  | "confirmed"
  | "failed"
  | "cancelled"
  | "demo_pending"
  | "demo_confirmed";

export interface CheckoutSessionRequest {
  websiteUrl: string;
  targetAudience: string;
  pricingTier: PricingTier;
  showcaseConsentGranted: boolean;
  notes?: string;
}

export interface CheckoutSessionResponse {
  sessionId: string;
  runId: string;
  checkoutUrl: string;
  provider: "dodo" | "demo" | "bypass";
  amountUsd: number;
  pricingTier: PricingTier;
  isDemo: boolean;
  paymentsDisabled?: boolean;
}

export interface PaymentVerificationResult {
  sessionId: string;
  runId: string;
  status: PaymentStatus;
  verifiedByServer: boolean;
  isDemo: boolean;
  message?: string;
}
