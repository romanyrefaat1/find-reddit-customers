"use client";

import { MotionConfig } from "framer-motion";
import { DemoRunsProvider } from "@/components/providers/demo-runs-provider";
import { Toaster } from "@/components/ui/sonner";
import { TooltipProvider } from "@/components/ui/tooltip";

export function AppProviders({ children }: { children: React.ReactNode }) {
  return (
    <MotionConfig reducedMotion="user">
      <TooltipProvider delayDuration={200}>
        <DemoRunsProvider>
          {children}
          <Toaster position="bottom-right" />
        </DemoRunsProvider>
      </TooltipProvider>
    </MotionConfig>
  );
}
