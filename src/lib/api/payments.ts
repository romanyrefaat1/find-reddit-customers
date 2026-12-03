import DodoPayments from "dodopayments";
import { BRAND_CONFIG } from "@/config/brand";
import type {
  CheckoutSessionRequest,
  CheckoutSessionResponse,
  PaymentVerificationResult,
} from "@/types/payment";
import { createResearchRun } from "./research";
import type { ApiResponse } from "./types";

/**
 * Server-side Dodo Payments adapter.
 * Can be turned off completely via ENABLE_DODO_PAYMENTS=false (or NEXT_PUBLIC_ENABLE_DODO_PAYMENTS=false).
 */
export function isDodoPaymentsEnabled(): boolean {
  const serverFlag = process.env.ENABLE_DODO_PAYMENTS;
  if (serverFlag !== undefined) {
    return serverFlag.trim().toLowerCase() === "true";
  }
  return BRAND_CONFIG.paymentsEnabled;
}

export function isDodoPaymentsConfigured(): boolean {
  return Boolean(
    process.env.DODO_PAYMENTS_API_KEY &&
      process.env.DODO_PAYMENTS_PRODUCT_ID_PRIVATE &&
      process.env.DODO_PAYMENTS_PRODUCT_ID_SHOWCASE
  );
}

export async function createCheckoutSession(
  input: CheckoutSessionRequest
): Promise<ApiResponse<CheckoutSessionResponse>> {
  const amountUsd =
    input.pricingTier === "showcase"
      ? BRAND_CONFIG.pricing.showcase.price
      : BRAND_CONFIG.pricing.private.price;

  if (input.pricingTier === "showcase" && !input.showcaseConsentGranted) {
    return {
      ok: false,
      statusCode: 400,
      error:
        "Explicit consent is required to select the $2.49 anonymized showcase option.",
    };
  }

  // Payments turned off -> create research run directly and bypass checkout
  if (!isDodoPaymentsEnabled()) {
    const runRes = await createResearchRun({
      websiteUrl: input.websiteUrl,
      targetAudience: input.targetAudience,
      pricingTier: input.pricingTier,
      showcaseConsentGranted: input.showcaseConsentGranted,
      notes: input.notes,
    });

    if (!runRes.ok || !runRes.data) {
      return {
        ok: false,
        statusCode: runRes.statusCode || 503,
        error:
          runRes.error ||
          "Payments are disabled, but the research run could not be created.",
      };
    }

    return {
      ok: true,
      isDemo: BRAND_CONFIG.isDemoMode,
      data: {
        sessionId: `bypass_${runRes.data.id}`,
        runId: runRes.data.id,
        checkoutUrl: `/app/runs/${runRes.data.id}`,
        provider: "bypass",
        amountUsd: 0,
        pricingTier: input.pricingTier,
        isDemo: BRAND_CONFIG.isDemoMode,
        paymentsDisabled: true,
      },
    };
  }

  const runId = `run-${Date.now().toString(36)}`;
  const appUrl =
    process.env.NEXT_PUBLIC_APP_URL?.replace(/\/$/, "") ||
    "http://localhost:3000";

  if (BRAND_CONFIG.isDemoMode || !isDodoPaymentsConfigured()) {
    const sessionId = `demo_chk_${Date.now().toString(36)}`;
    const params = new URLSearchParams({
      sessionId,
      tier: input.pricingTier,
      demoCheckout: "1",
    });
    return {
      ok: true,
      isDemo: true,
      data: {
        sessionId,
        runId,
        checkoutUrl: `/app/runs/${runId}?${params.toString()}`,
        provider: "demo",
        amountUsd,
        pricingTier: input.pricingTier,
        isDemo: true,
        paymentsDisabled: false,
      },
    };
  }

  try {
    const client = new DodoPayments({
      bearerToken: process.env.DODO_PAYMENTS_API_KEY,
    });

    const productId =
      input.pricingTier === "showcase"
        ? process.env.DODO_PAYMENTS_PRODUCT_ID_SHOWCASE!
        : process.env.DODO_PAYMENTS_PRODUCT_ID_PRIVATE!;

    const session = await client.checkoutSessions.create({
      product_cart: [{ product_id: productId, quantity: 1 }],
      return_url: `${appUrl}/app/runs/${runId}?checkout_return=1`,
      metadata: {
        run_id: runId,
        pricing_tier: input.pricingTier,
        showcase_consent_granted: String(input.showcaseConsentGranted),
        website_url: input.websiteUrl,
      },
    });

    if (!session.checkout_url || !session.session_id) {
      return {
        ok: false,
        statusCode: 502,
        error: "Payment provider did not return a hosted checkout URL.",
      };
    }

    return {
      ok: true,
      isDemo: false,
      data: {
        sessionId: session.session_id,
        runId,
        checkoutUrl: session.checkout_url,
        provider: "dodo",
        amountUsd,
        pricingTier: input.pricingTier,
        isDemo: false,
        paymentsDisabled: false,
      },
    };
  } catch (err) {
    return {
      ok: false,
      statusCode: 502,
      error:
        err instanceof Error
          ? `Checkout session error: ${err.message}`
          : "Unable to create Dodo Payments checkout session.",
    };
  }
}

export async function verifyCheckoutSession(
  sessionId: string,
  runId: string
): Promise<ApiResponse<PaymentVerificationResult>> {
  if (!isDodoPaymentsEnabled() || sessionId.startsWith("bypass_")) {
    return {
      ok: true,
      isDemo: BRAND_CONFIG.isDemoMode,
      data: {
        sessionId,
        runId,
        status: "confirmed",
        verifiedByServer: true,
        isDemo: BRAND_CONFIG.isDemoMode,
        message: "Dodo Payments is disabled; checkout bypassed.",
      },
    };
  }

  if (BRAND_CONFIG.isDemoMode || sessionId.startsWith("demo_chk_")) {
    return {
      ok: true,
      isDemo: true,
      data: {
        sessionId,
        runId,
        status: "demo_pending",
        verifiedByServer: false,
        isDemo: true,
        message: "Mock checkout session awaiting simulated user confirmation.",
      },
    };
  }

  if (!isDodoPaymentsConfigured()) {
    return {
      ok: false,
      statusCode: 503,
      error: "Dodo Payments credentials are not configured on the server.",
    };
  }

  try {
    const apiBase =
      process.env.DODO_PAYMENTS_ENVIRONMENT === "test_mode"
        ? "https://test.dodopayments.com"
        : "https://live.dodopayments.com";

    const response = await fetch(
      `${apiBase}/checkouts/${encodeURIComponent(sessionId)}`,
      {
        headers: {
          Authorization: `Bearer ${process.env.DODO_PAYMENTS_API_KEY}`,
          "Content-Type": "application/json",
        },
        cache: "no-store",
      }
    );

    if (!response.ok) {
      return {
        ok: false,
        statusCode: response.status,
        error: `Unable to verify checkout session (HTTP ${response.status}).`,
      };
    }

    const session = (await response.json()) as {
      payment_status?: string | null;
    };
    const paymentStatus = session.payment_status ?? null;

    if (paymentStatus === "succeeded") {
      return {
        ok: true,
        isDemo: false,
        data: {
          sessionId,
          runId,
          status: "confirmed",
          verifiedByServer: true,
          isDemo: false,
        },
      };
    }

    if (paymentStatus === "failed" || paymentStatus === "cancelled") {
      return {
        ok: true,
        isDemo: false,
        data: {
          sessionId,
          runId,
          status: "failed",
          verifiedByServer: true,
          isDemo: false,
          message: `Payment status reported as ${paymentStatus}.`,
        },
      };
    }

    return {
      ok: true,
      isDemo: false,
      data: {
        sessionId,
        runId,
        status: "pending",
        verifiedByServer: true,
        isDemo: false,
        message: "Waiting for server-side payment confirmation.",
      },
    };
  } catch (err) {
    return {
      ok: false,
      statusCode: 502,
      error:
        err instanceof Error
          ? `Unable to verify payment: ${err.message}`
          : "Unable to verify payment status.",
    };
  }
}
