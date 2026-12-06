import * as React from "react";
import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "@/lib/utils";

const badgeVariants = cva(
  "inline-flex items-center rounded-md border px-2 py-0.5 text-xs font-medium transition-colors",
  {
    variants: {
      variant: {
        default:
          "border-[var(--axiom-border-strong)] bg-[var(--axiom-bg-elevated)] text-[var(--axiom-text-primary)]",
        healthy:
          "border-[color-mix(in_srgb,var(--axiom-status-healthy)_40%,transparent)] bg-[var(--axiom-status-healthy-tint)] text-[var(--axiom-status-healthy)]",
        warning:
          "border-[color-mix(in_srgb,var(--axiom-status-warning)_40%,transparent)] bg-[var(--axiom-status-warning-tint)] text-[var(--axiom-status-warning)]",
        critical:
          "border-[color-mix(in_srgb,var(--axiom-status-critical)_40%,transparent)] bg-[var(--axiom-status-critical-tint)] text-[var(--axiom-status-critical)]",
        info:
          "border-[color-mix(in_srgb,var(--axiom-accent-secondary)_40%,transparent)] bg-[var(--axiom-accent-secondary-tint)] text-[var(--axiom-accent-secondary)]",
      },
    },
    defaultVariants: {
      variant: "default",
    },
  }
);

export interface BadgeProps
  extends React.HTMLAttributes<HTMLDivElement>,
    VariantProps<typeof badgeVariants> {}

export function Badge({ className, variant, ...props }: BadgeProps) {
  return <div className={cn(badgeVariants({ variant }), className)} {...props} />;
}
