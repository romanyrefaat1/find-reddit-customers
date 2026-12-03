"use client";

import { useState } from "react";
import { ChevronDown } from "lucide-react";
import { BRAND_CONFIG } from "@/config/brand";
import { cn } from "@/lib/utils";

const FAQS = [
  {
    q: `How does ${BRAND_CONFIG.name} find potential customers?`,
    a: "You provide your website URL and a description of your target audience. Our research agent analyzes what your product solves, searches relevant Reddit discussions for people describing those exact problems, evaluates the context, and ranks the strongest opportunities.",
  },
  {
    q: "What information do I need to provide?",
    a: "Only two things: your website URL and a plain-English description of who you are trying to reach. You do not need to configure scraping rules or write complex search queries.",
  },
  {
    q: "What do I receive after a research run?",
    a: "Every completed run produces three files you can inspect directly in the browser or download individually (or together as a ZIP): results.csv (structured, ranked prospects with scoring columns), results.md (an executive research report), and log.md (the agent's execution log).",
  },
  {
    q: "How does the scoring system work?",
    a: "Each candidate conversation is scored out of 10 using four weighted criteria: Problem-product fit (40%), Switching / purchase intent (30%), Recency (15%), and Evidence quality (15%). You can inspect the exact raw score and weighted contribution for every prospect.",
  },
  {
    q: "Are these guaranteed customers?",
    a: "No. A high score indicates a strong problem match and buying signal in a public discussion, not a guaranteed buyer. You should always review the original Reddit thread, check any review warnings, and verify fit before reaching out.",
  },
  {
    q: "Can I use the results for outreach?",
    a: "Yes. Each prospect includes the original Reddit URL and a suggested outreach angle. We recommend helpful, non-spammy replies that address the person's stated problem rather than automated mass messaging.",
  },
  {
    q: "What is the difference between $2.99 and $2.49?",
    a: "Both options run the exact same research agent and deliver the same three files. At $2.99, your results remain completely private. At $2.49, you explicitly grant permission for us to publish a sanitized, anonymized summary or redacted example on our landing page—never usernames, direct Reddit URLs, or raw private inputs.",
  },
  {
    q: "Is this a subscription?",
    a: "No. You pay per research run with no recurring monthly commitment.",
  },
];

export function FaqSection() {
  const [openIndex, setOpenIndex] = useState<number | null>(0);

  return (
    <section id="faq" className="bg-background py-16 sm:py-20">
      <div className="mx-auto max-w-4xl px-4 sm:px-6 lg:px-8">
        <div>
          <p className="text-xs font-semibold uppercase tracking-wider text-primary">
            FAQ
          </p>
          <h2 className="mt-2 text-2xl font-semibold tracking-tight text-foreground sm:text-3xl">
            Honest answers before you run a search
          </h2>
          <p className="mt-3 text-base text-muted-foreground">
            {BRAND_CONFIG.name} is designed to surface high-signal Reddit
            conversations—not to claim it finds every conversation on Reddit.
          </p>
        </div>

        <div className="mt-8 divide-y divide-border rounded-lg border border-border bg-surface">
          {FAQS.map((item, idx) => {
            const isOpen = openIndex === idx;
            return (
              <div key={item.q}>
                <button
                  type="button"
                  aria-expanded={isOpen}
                  onClick={() => setOpenIndex(isOpen ? null : idx)}
                  className="flex w-full items-center justify-between gap-4 px-5 py-4 text-left text-sm font-medium text-foreground transition-colors hover:bg-surface-subtle/50 sm:px-6"
                >
                  <span>{item.q}</span>
                  <ChevronDown
                    className={cn(
                      "h-4 w-4 shrink-0 text-muted-foreground transition-transform duration-200",
                      isOpen && "rotate-180 text-primary"
                    )}
                  />
                </button>
                {isOpen && (
                  <div className="px-5 pb-4 text-sm leading-relaxed text-muted-foreground sm:px-6">
                    {item.a}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      </div>
    </section>
  );
}
