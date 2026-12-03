import type { Metadata } from "next";
import { BetaLanding } from "@/components/beta/beta-landing";
import { BRAND_CONFIG } from "@/config/brand";

export const metadata: Metadata = {
  title: `${BRAND_CONFIG.name} — Private Beta Waitlist`,
  description: BRAND_CONFIG.description,
};

export default function BetaPage() {
  return <BetaLanding />;
}
