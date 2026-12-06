"use client";

import * as React from "react";
import { useRouter } from "next/navigation";
import {
  Activity,
  BarChart3,
  BookOpen,
  Command,
  Cpu,
  Download,
  FileSearch,
  FolderKanban,
  GitBranch,
  History,
  LayoutDashboard,
  MessageSquareMore,
  Moon,
  Plus,
  Settings,
  ShieldCheck,
  SlidersHorizontal,
  Sun,
} from "lucide-react";
import { useAxiomTheme } from "@/components/providers/theme-provider";
import { AccessibleDialog } from "@/components/ui/dialog";
import { Input } from "@/components/ui/form-primitives";
import { useTendersQuery } from "@/hooks/use-axiom";
import { cn } from "@/lib/utils";

interface PaletteItem {
  id: string;
  label: string;
  group: string;
  href?: string;
  action?: () => void;
  icon: React.ComponentType<{ className?: string }>;
}

export function CommandPalette({
  open,
  onClose,
  activeTenderId,
}: {
  open: boolean;
  onClose: () => void;
  activeTenderId: string | null;
}) {
  const router = useRouter();
  const { theme, toggleTheme } = useAxiomTheme();
  const tenders = useTendersQuery();
  const [query, setQuery] = React.useState("");
  const [selectedIdx, setSelectedIdx] = React.useState(0);

  const items: PaletteItem[] = React.useMemo(() => {
    const base: PaletteItem[] = [
      { id: "dash", label: "Go to Dashboard", group: "Workspace", href: "/dashboard", icon: LayoutDashboard },
      { id: "tenders", label: "Go to Tender Packs", group: "Workspace", href: "/tenders", icon: FolderKanban },
      { id: "new-tender", label: "New Tender Upload Wizard", group: "Workspace", href: "/tenders/new", icon: Plus },
      { id: "bench", label: "Open Comparative Benchmarks", group: "Workspace", href: "/benchmarks", icon: BarChart3 },
      { id: "settings", label: "Open Workspace Settings", group: "Workspace", href: "/settings", icon: Settings },
      { id: "docs", label: "Open Architecture Docs", group: "Workspace", href: "/docs", icon: BookOpen },
      {
        id: "theme",
        label: `Switch Theme (Current: ${theme === "dark" ? "Dark" : "Light"})`,
        group: "Preferences",
        action: () => toggleTheme(),
        icon: theme === "dark" ? Sun : Moon,
      },
    ];

    if (activeTenderId) {
      base.push(
        { id: "t-ov", label: "Tender Overview", group: "Active Tender", href: `/tenders/${activeTenderId}`, icon: FolderKanban },
        { id: "t-proc", label: "Live Processing Stages", group: "Active Tender", href: `/tenders/${activeTenderId}/processing`, icon: Activity },
        { id: "t-pumps", label: "Pump Explorer", group: "Active Tender", href: `/tenders/${activeTenderId}/pumps`, icon: Cpu },
        { id: "t-comp", label: "Compliance Center", group: "Active Tender", href: `/tenders/${activeTenderId}/compliance`, icon: ShieldCheck },
        { id: "t-ev", label: "Evidence Explorer (Split Screen)", group: "Active Tender", href: `/tenders/${activeTenderId}/evidence`, icon: FileSearch },
        { id: "t-zl", label: "Zero-Loss Auditor", group: "Active Tender", href: `/tenders/${activeTenderId}/zero-loss`, icon: ShieldCheck },
        { id: "t-eng", label: "Engineering Laboratory", group: "Active Tender", href: `/tenders/${activeTenderId}/engineering`, icon: SlidersHorizontal },
        { id: "t-rev", label: "Tender Time Machine", group: "Active Tender", href: `/tenders/${activeTenderId}/revisions`, icon: History },
        { id: "t-graph", label: "Knowledge Graph", group: "Active Tender", href: `/tenders/${activeTenderId}/graph`, icon: GitBranch },
        { id: "t-clr", label: "Clarification Center", group: "Active Tender", href: `/tenders/${activeTenderId}/clarifications`, icon: MessageSquareMore },
        { id: "t-perf", label: "HyperCore Performance Monitor", group: "Active Tender", href: `/tenders/${activeTenderId}/performance`, icon: BarChart3 },
        { id: "t-exp", label: "Export Deliverables (Excel / PDF / JSON)", group: "Active Tender", href: `/tenders/${activeTenderId}/export`, icon: Download }
      );
    }

    for (const t of tenders.data?.items ?? []) {
      base.push({
        id: `tender-${t.id}`,
        label: `Open Tender: ${t.title}`,
        group: "Tender Packs",
        href: `/tenders/${t.id}`,
        icon: FolderKanban,
      });
    }

    const q = query.trim().toLowerCase();
    if (!q) return base;
    return base.filter(
      (item) =>
        item.label.toLowerCase().includes(q) || item.group.toLowerCase().includes(q)
    );
  }, [activeTenderId, query, tenders.data?.items, theme, toggleTheme]);

  React.useEffect(() => {
    setSelectedIdx(0);
  }, [query, open]);

  const executeItem = React.useCallback(
    (item: PaletteItem | undefined) => {
      if (!item) return;
      onClose();
      if (item.href) {
        router.push(item.href);
      } else if (item.action) {
        item.action();
      }
    },
    [onClose, router]
  );

  const handleKeyDown = (event: React.KeyboardEvent<HTMLInputElement>) => {
    if (event.key === "ArrowDown") {
      event.preventDefault();
      setSelectedIdx((prev) => Math.min(Math.max(items.length - 1, 0), prev + 1));
    } else if (event.key === "ArrowUp") {
      event.preventDefault();
      setSelectedIdx((prev) => Math.max(0, prev - 1));
    } else if (event.key === "Enter") {
      event.preventDefault();
      executeItem(items[selectedIdx]);
    }
  };

  return (
    <AccessibleDialog
      open={open}
      onClose={onClose}
      title="Command Palette"
      description="Jump to any tender view, switch tenders, or run workspace shortcuts."
    >
      <div className="space-y-3">
        <div className="relative">
          <Command className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-[var(--axiom-text-muted)]" />
          <Input
            autoFocus
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={handleKeyDown}
            placeholder="Type a route, tender name, or action..."
            className="pl-9"
            aria-label="Command search"
          />
        </div>

        <div className="max-h-72 space-y-1 overflow-y-auto pr-1" role="listbox">
          {items.length === 0 ? (
            <p className="py-6 text-center text-xs text-[var(--axiom-text-muted)]">
              No matching commands found.
            </p>
          ) : (
            items.map((item, idx) => {
              const Icon = item.icon;
              const selected = idx === selectedIdx;
              return (
                <button
                  key={item.id}
                  type="button"
                  role="option"
                  aria-selected={selected}
                  onClick={() => executeItem(item)}
                  className={cn(
                    "flex w-full items-center justify-between rounded-md px-3 py-2 text-left text-xs transition-colors",
                    selected
                      ? "bg-[var(--axiom-accent-primary-tint)] text-[var(--axiom-text-primary)]"
                      : "text-[var(--axiom-text-secondary)] hover:bg-[var(--axiom-bg-elevated)] hover:text-[var(--axiom-text-primary)]"
                  )}
                >
                  <span className="flex items-center gap-2.5 font-medium">
                    <Icon className="h-3.5 w-3.5 shrink-0 text-[var(--axiom-accent-secondary)]" />
                    {item.label}
                  </span>
                  <span className="rounded bg-[var(--axiom-bg-elevated)] px-1.5 py-0.5 text-[10px] text-[var(--axiom-text-muted)]">
                    {item.group}
                  </span>
                </button>
              );
            })
          )}
        </div>
      </div>
    </AccessibleDialog>
  );
}
