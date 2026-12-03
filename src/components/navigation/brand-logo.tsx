import Link from "next/link";
import { BRAND_CONFIG } from "@/config/brand";
import { cn } from "@/lib/utils";

interface BrandLogoProps {
  href?: string;
  className?: string;
}

export function BrandLogo({ href = "/", className }: BrandLogoProps) {
  return (
    <Link
      href={href}
      className={cn(
        "inline-flex items-center gap-2.5 text-foreground transition-opacity hover:opacity-85 focus-visible:rounded-md",
        className
      )}
    >
      <span
        aria-hidden="true"
        className="flex h-7 w-7 items-center justify-center rounded-md border border-primary/25 bg-primary-soft text-primary"
      >
        <svg
          width="15"
          height="15"
          viewBox="0 0 16 16"
          fill="none"
          xmlns="http://www.w3.org/2000/svg"
        >
          <circle cx="7" cy="7" r="4.5" stroke="currentColor" strokeWidth="1.75" />
          <path
            d="M10.5 10.5L14 14"
            stroke="currentColor"
            strokeWidth="1.75"
            strokeLinecap="round"
          />
          <circle cx="7" cy="7" r="1.5" fill="currentColor" />
        </svg>
      </span>
      <span className="text-[15px] font-semibold tracking-tight text-foreground">
        {BRAND_CONFIG.name}
      </span>
    </Link>
  );
}
