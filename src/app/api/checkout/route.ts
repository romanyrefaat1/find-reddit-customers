import { NextResponse } from "next/server";
import { createCheckoutSession } from "@/lib/api/payments";
import { validateAndNormalizeWebsiteUrl } from "@/lib/utils";
import type { CheckoutSessionRequest } from "@/types/payment";

export async function POST(req: Request) {
  try {
    const body = (await req.json()) as Partial<CheckoutSessionRequest>;

    const urlCheck = validateAndNormalizeWebsiteUrl(body.websiteUrl ?? "");
    if (!urlCheck.valid) {
      return NextResponse.json(
        { ok: false, error: urlCheck.error || "Invalid website URL." },
        { status: 400 }
      );
    }

    const audience = (body.targetAudience ?? "").trim();
    if (audience.length < 15) {
      return NextResponse.json(
        {
          ok: false,
          error:
            "Please describe your target audience in at least 15 characters.",
        },
        { status: 400 }
      );
    }

    const pricingTier = body.pricingTier === "showcase" ? "showcase" : "private";
    const showcaseConsentGranted = Boolean(body.showcaseConsentGranted);

    const result = await createCheckoutSession({
      websiteUrl: urlCheck.normalized,
      targetAudience: audience,
      pricingTier,
      showcaseConsentGranted,
      notes: body.notes?.trim() || undefined,
    });

    if (!result.ok || !result.data) {
      return NextResponse.json(
        { ok: false, error: result.error || "Failed to start checkout." },
        { status: result.statusCode || 500 }
      );
    }

    return NextResponse.json({
      ok: true,
      data: result.data,
      isDemo: result.isDemo,
    });
  } catch {
    return NextResponse.json(
      { ok: false, error: "Invalid request payload." },
      { status: 400 }
    );
  }
}
