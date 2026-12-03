import { Suspense } from "react";
import type { Metadata } from "next";
import { NewResearchForm } from "@/components/forms/new-research-form";
import { Skeleton } from "@/components/ui/skeleton";

export const metadata: Metadata = {
  title: "New Research Run",
};

export default function NewResearchPage() {
  return (
    <Suspense
      fallback={
        <div className="mx-auto max-w-2xl space-y-4">
          <Skeleton className="h-8 w-48" />
          <Skeleton className="h-64 w-full rounded-lg" />
        </div>
      }
    >
      <NewResearchForm />
    </Suspense>
  );
}
