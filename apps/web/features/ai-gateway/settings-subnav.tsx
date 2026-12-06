"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { cn } from "@/lib/utils";

const SUBNAV_ITEMS = [
  { href: "/settings", label: "System & Retention" },
  { href: "/settings/ai-providers", label: "AI Providers" },
  { href: "/settings/model-routing", label: "Model Routing" },
  { href: "/settings/fallback", label: "Fallback Configuration" },
  { href: "/settings/budgets", label: "Processing Budgets" },
  { href: "/hypercore/ai-usage", label: "HyperCore → AI Usage" },
];

export function SettingsSubnav() {
  const pathname = usePathname();
  return (
    <nav
      aria-label="Settings & AI Gateway navigation"
      className="flex flex-wrap items-center gap-1.5 border-b border-[var(--axiom-border-subtle)] pb-3"
    >
      {SUBNAV_ITEMS.map((item) => {
        const active = pathname === item.href;
        return (
          <Link
            key={item.href}
            href={item.href}
            className={cn(
              "rounded-md px-3 py-1.5 text-xs font-medium transition-colors",
              active
                ? "bg-[var(--axiom-accent-primary-tint)] text-[var(--axiom-accent-primary)] border border-[color-mix(in_srgb,var(--axiom-accent-primary)_40%,transparent)]"
                : "text-[var(--axiom-text-secondary)] hover:bg-[var(--axiom-bg-elevated)] hover:text-[var(--axiom-text-primary)] border border-transparent"
            )}
          >
            {item.label}
          </Link>
        );
      })}
    </nav>
  );
}
