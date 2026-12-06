import * as React from "react";
import { AlertCircle, CheckCircle2, Info, TriangleAlert } from "lucide-react";
import { cn } from "@/lib/utils";

interface AlertProps extends React.HTMLAttributes<HTMLDivElement> {
  variant?: "info" | "healthy" | "warning" | "critical";
  title?: string;
}

const variantClasses = {
  info: "border-[color-mix(in_srgb,var(--axiom-accent-secondary)_38%,transparent)] bg-[var(--axiom-accent-secondary-tint)] text-[var(--axiom-text-primary)]",
  healthy:
    "border-[color-mix(in_srgb,var(--axiom-status-healthy)_38%,transparent)] bg-[var(--axiom-status-healthy-tint)] text-[var(--axiom-text-primary)]",
  warning:
    "border-[color-mix(in_srgb,var(--axiom-status-warning)_38%,transparent)] bg-[var(--axiom-status-warning-tint)] text-[var(--axiom-text-primary)]",
  critical:
    "border-[color-mix(in_srgb,var(--axiom-status-critical)_38%,transparent)] bg-[var(--axiom-status-critical-tint)] text-[var(--axiom-text-primary)]",
};

const iconColorClasses = {
  info: "text-[var(--axiom-accent-secondary)]",
  healthy: "text-[var(--axiom-status-healthy)]",
  warning: "text-[var(--axiom-status-warning)]",
  critical: "text-[var(--axiom-status-critical)]",
};

const variantIcons = {
  info: Info,
  healthy: CheckCircle2,
  warning: TriangleAlert,
  critical: AlertCircle,
};

export function Alert({
  variant = "info",
  title,
  children,
  className,
  ...props
}: AlertProps) {
  const Icon = variantIcons[variant];
  return (
    <div
      role="alert"
      className={cn(
        "flex items-start gap-3 rounded-lg border px-4 py-3 text-sm",
        variantClasses[variant],
        className
      )}
      {...props}
    >
      <Icon className={cn("mt-0.5 h-4 w-4 shrink-0", iconColorClasses[variant])} />
      <div className="space-y-1 min-w-0 flex-1">
        {title ? <div className="font-semibold text-[var(--axiom-text-primary)]">{title}</div> : null}
        <div className="text-xs text-[var(--axiom-text-secondary)]">{children}</div>
      </div>
    </div>
  );
}

export function Skeleton({ className }: { className?: string }) {
  return (
    <div
      className={cn("animate-pulse rounded-md bg-[var(--axiom-bg-elevated)]", className)}
    />
  );
}
