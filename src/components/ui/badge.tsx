import * as React from "react";
import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "@/lib/utils";

const badgeVariants = cva(
  "inline-flex items-center gap-1 rounded-md border px-2 py-0.5 text-xs font-medium transition-colors",
  {
    variants: {
      variant: {
        default: "border-primary/20 bg-primary-soft text-accent-foreground",
        secondary: "border-border bg-surface-subtle text-foreground",
        outline: "border-border bg-surface text-muted-foreground",
        warning: "border-amber-200 bg-warning-soft text-warning-foreground",
        destructive: "border-red-200 bg-destructive-soft text-destructive",
        tierA: "border-primary/25 bg-primary-soft text-[#125C48]",
        tierB: "border-emerald-200/80 bg-emerald-50/70 text-emerald-800",
        tierC: "border-amber-200 bg-amber-50/70 text-amber-800",
        tierD: "border-border bg-surface-subtle text-muted-foreground",
      },
    },
    defaultVariants: {
      variant: "secondary",
    },
  }
);

export interface BadgeProps
  extends React.HTMLAttributes<HTMLDivElement>,
    VariantProps<typeof badgeVariants> {}

function Badge({ className, variant, ...props }: BadgeProps) {
  return (
    <div className={cn(badgeVariants({ variant }), className)} {...props} />
  );
}

export { Badge, badgeVariants };
