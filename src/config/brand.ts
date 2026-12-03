export const BRAND_CONFIG = {
  name: "FindRedditCustomers",
  tagline: "Customer discovery from real Reddit conversations.",
  description:
    "Give us your website and target audience. Our research agent discovers relevant Reddit conversations, identifies potential customers, and ranks the opportunities worth pursuing.",
  copyrightYear: new Date().getFullYear(),
  pricing: {
    private: {
      id: "private" as const,
      label: "Private results",
      shortLabel: "Keep my results private",
      price: 2.99,
      priceFormatted: "$2.99",
      description: "Your research stays private.",
      badge: "Standard",
    },
    showcase: {
      id: "showcase" as const,
      label: "Help us grow",
      shortLabel: "Help us showcase anonymized results",
      price: 2.49,
      priceFormatted: "$2.49",
      savingsFormatted: "$0.50",
      description:
        "Let us showcase a sanitized, anonymized example of your results on our landing page.",
      consentLabel:
        "I grant FindRedditCustomers permission to publish a sanitized, anonymized summary or redacted example from this run on its public landing page.",
      badge: "Save $0.50",
    },
  },
  scoringFactors: [
    {
      key: "problem_product_fit",
      label: "Problem-product fit",
      weight: 0.4,
      weightLabel: "40%",
      description: "How closely the user's stated problem matches what your product solves.",
    },
    {
      key: "switching_purchase_intent",
      label: "Switching / purchase intent",
      weight: 0.3,
      weightLabel: "30%",
      description: "Signals that the author is actively seeking a solution, tool, or alternative.",
    },
    {
      key: "recency",
      label: "Recency",
      weight: 0.15,
      weightLabel: "15%",
      description: "How recently the conversation occurred so outreach remains timely.",
    },
    {
      key: "evidence_quality",
      label: "Evidence quality",
      weight: 0.15,
      weightLabel: "15%",
      description: "Clarity, specificity, and verifiability of the excerpted conversation.",
    },
  ] as const,
  navLinks: [
    { label: "How it works", href: "/#how-it-works" },
    { label: "Sample results", href: "/#sample-results" },
    { label: "Pricing", href: "/#pricing" },
    { label: "FAQ", href: "/#faq" },
  ],
  isDemoMode: process.env.NEXT_PUBLIC_DEMO_MODE === "true",
  paymentsEnabled: process.env.NEXT_PUBLIC_ENABLE_DODO_PAYMENTS === "true",
} as const;
