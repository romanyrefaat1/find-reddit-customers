import { Globe, SearchCheck, FileStack } from "lucide-react";

const STEPS = [
  {
    number: "01",
    title: "Tell us what you sell",
    description:
      "Provide your website and describe your ideal audience. No complex keyword lists or boolean filters required.",
    icon: Globe,
  },
  {
    number: "02",
    title: "Let the agent research",
    description:
      "The agent searches Reddit conversations and evaluates their relevance, intent, recency, and evidence quality.",
    icon: SearchCheck,
  },
  {
    number: "03",
    title: "Get actionable opportunities",
    description:
      "Receive a ranked CSV of prospects, a complete Markdown research report, and the full agent execution log.",
    icon: FileStack,
  },
];

export function HowItWorksSection() {
  return (
    <section
      id="how-it-works"
      className="border-b border-border bg-surface py-16 sm:py-20"
    >
      <div className="mx-auto max-w-6xl px-4 sm:px-6 lg:px-8">
        <div className="max-w-2xl">
          <p className="text-xs font-semibold uppercase tracking-wider text-primary">
            How it works
          </p>
          <h2 className="mt-2 text-2xl font-semibold tracking-tight text-foreground sm:text-3xl">
            From your website to ranked buyer conversations
          </h2>
          <p className="mt-3 text-base text-muted-foreground">
            Built for customer discovery—not vanity subreddit charts. Every run
            produces structured evidence you can review immediately.
          </p>
        </div>

        <div className="mt-10 grid gap-6 md:grid-cols-3">
          {STEPS.map((step) => {
            const Icon = step.icon;
            return (
              <div
                key={step.number}
                className="flex flex-col justify-between rounded-lg border border-border bg-background p-6 transition-colors hover:border-[#D3D9D5]"
              >
                <div>
                  <div className="flex items-center justify-between">
                    <span className="font-mono text-xs font-semibold text-primary">
                      {step.number}
                    </span>
                    <span className="flex h-8 w-8 items-center justify-center rounded-md border border-border bg-surface text-foreground">
                      <Icon className="h-4 w-4" />
                    </span>
                  </div>
                  <h3 className="mt-5 text-base font-semibold text-foreground">
                    {step.title}
                  </h3>
                  <p className="mt-2 text-sm leading-relaxed text-muted-foreground">
                    {step.description}
                  </p>
                </div>
              </div>
            );
          })}
        </div>
      </div>
    </section>
  );
}
