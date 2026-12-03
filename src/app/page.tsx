import { SiteFooter } from "@/components/navigation/site-footer";
import { SiteNavbar } from "@/components/navigation/site-navbar";
import { FaqSection } from "@/components/landing/faq-section";
import { HeroSection } from "@/components/landing/hero-section";
import { HowItWorksSection } from "@/components/landing/how-it-works-section";
import { PricingSection } from "@/components/landing/pricing-section";
import { SampleResultsSection } from "@/components/landing/sample-results-section";

export default function LandingPage() {
  return (
    <div className="flex min-h-screen flex-col bg-background">
      <SiteNavbar />
      <main className="flex-1">
        <HeroSection />
        <HowItWorksSection />
        <SampleResultsSection />
        <PricingSection />
        <FaqSection />
      </main>
      <SiteFooter />
    </div>
  );
}
