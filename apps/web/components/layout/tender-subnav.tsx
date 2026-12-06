"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  Activity,
  BarChart3,
  Cpu,
  Download,
  FileSearch,
  FlaskConical,
  GitBranch,
  History,
  LayoutList,
  MessageSquareMore,
  ShieldCheck,
  Sparkles,
} from "lucide-react";
import { cn } from "@/lib/utils";

export function TenderSubnav({ tenderId }: { tenderId: string }) {
  const pathname = usePathname();
  const base = `/tenders/${tenderId}`;

  const links = [
    { href: base, label: "Overview", icon: LayoutList, exact: true },
    { href: `${base}/processing`, label: "Processing", icon: Activity, exact: false },
    { href: `${base}/pumps`, label: "Pumps", icon: Cpu, exact: false },
    { href: `${base}/compliance`, label: "Compliance", icon: ShieldCheck, exact: false },
    { href: `${base}/evidence`, label: "Evidence", icon: FileSearch, exact: false },
    { href: `${base}/zero-loss`, label: "Zero-Loss", icon: Sparkles, exact: false },
    { href: `${base}/engineering`, label: "Engineering", icon: FlaskConical, exact: false },
    { href: `${base}/revisions`, label: "Revisions", icon: History, exact: false },
    { href: `${base}/graph`, label: "Graph", icon: GitBranch, exact: false },
    { href: `${base}/clarifications`, label: "Clarifications", icon: MessageSquareMore, exact: false },
    { href: `${base}/performance`, label: "Performance", icon: BarChart3, exact: false },
    { href: `${base}/export`, label: "Export", icon: Download, exact: false },
  ];

  return (
    <nav
      aria-label="Tender intelligence sections"
      className="flex flex-wrap items-center gap-1.5 rounded-lg border border-[var(--axiom-border-subtle)] bg-[var(--axiom-bg-surface)] p-1.5"
    >
      {links.map((item) => {
        const Icon = item.icon;
        const active = item.exact ? pathname === item.href : pathname.startsWith(item.href);
        return (
          <Link
            key={item.href}
            href={item.href}
            className={cn(
              "inline-flex items-center gap-1.5 rounded-md px-2.5 py-1.5 text-xs font-medium transition-colors",
              active
                ? "bg-[var(--axiom-accent-primary)] text-white"
                : "text-[var(--axiom-text-secondary)] hover:bg-[var(--axiom-bg-elevated)] hover:text-[var(--axiom-text-primary)]"
            )}
          >
            <Icon className="h-3.5 w-3.5 shrink-0" />
            <span>{item.label}</span>
          </Link>
        );
      })}
    </nav>
  );
}
