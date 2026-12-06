"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { Activity, BookOpen, Cpu, FolderKanban, ShieldCheck } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { useHealthQuery, useReadinessQuery } from "@/hooks/use-axiom";
import { cn } from "@/lib/utils";

const navItems = [
  { href: "/workspace", label: "Command Center", icon: Activity },
  { href: "/tenders", label: "Tender Packs", icon: FolderKanban },
  { href: "/docs", label: "Documentation", icon: BookOpen },
];

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const health = useHealthQuery();
  const readiness = useReadinessQuery();

  const backendHealthy = health.isSuccess && health.data.status === "ok";
  const dbReady = readiness.isSuccess && readiness.data.database_ready;

  return (
    <div className="min-h-screen bg-[#0b0f14] text-[#f3f6fa]">
      <header className="sticky top-0 z-30 border-b border-[#263244] bg-[#0b0f14]/95 backdrop-blur">
        <div className="mx-auto flex max-w-7xl items-center justify-between px-6 py-3">
          <div className="flex items-center gap-6">
            <Link href="/" className="flex items-center gap-2.5">
              <div className="flex h-8 w-8 items-center justify-center rounded-md border border-blue-500/40 bg-blue-500/15 text-blue-400">
                <Cpu className="h-4 w-4" />
              </div>
              <div>
                <div className="text-sm font-bold tracking-wider text-[#f3f6fa]">AXIOM</div>
                <div className="text-[11px] text-[#9fb0c4]">
                  Zero-Loss Industrial Tender Intelligence
                </div>
              </div>
            </Link>

            <nav className="hidden items-center gap-1 md:flex">
              {navItems.map((item) => {
                const Icon = item.icon;
                const active = pathname === item.href;
                return (
                  <Link
                    key={item.href}
                    href={item.href}
                    className={cn(
                      "flex items-center gap-2 rounded-md px-3 py-1.5 text-xs font-medium transition-colors",
                      active
                        ? "bg-[#18212d] text-[#f3f6fa]"
                        : "text-[#9fb0c4] hover:bg-[#121821] hover:text-[#f3f6fa]"
                    )}
                  >
                    <Icon className="h-3.5 w-3.5" />
                    {item.label}
                  </Link>
                );
              })}
            </nav>
          </div>

          <div className="flex items-center gap-2">
            {health.isLoading ? (
              <Badge variant="default">Probing API…</Badge>
            ) : backendHealthy ? (
              <Badge variant="healthy">API Online</Badge>
            ) : (
              <Badge variant="critical">API Unreachable</Badge>
            )}

            {readiness.isLoading ? null : dbReady ? (
              <Badge variant="info" className="gap-1">
                <ShieldCheck className="h-3 w-3" />
                DB Ready
              </Badge>
            ) : (
              <Badge variant="warning">Readiness Degraded</Badge>
            )}
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-7xl px-6 py-6">{children}</main>
    </div>
  );
}
