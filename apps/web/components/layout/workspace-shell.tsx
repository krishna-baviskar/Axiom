"use client";

import * as React from "react";
import Link from "next/link";
import { useParams, usePathname, useRouter } from "next/navigation";
import {
  BarChart3,
  Bell,
  BookOpen,
  ChevronRight,
  Command,
  Cpu,
  FolderKanban,
  HelpCircle,
  LayoutDashboard,
  LogOut,
  Menu,
  Moon,
  PanelLeftClose,
  PanelLeftOpen,
  Plus,
  Search,
  Settings,
  ShieldCheck,
  Sun,
  X,
} from "lucide-react";
import { AxiomLogoMark } from "@/components/marketing/motion-primitives";
import { useAxiomTheme } from "@/components/providers/theme-provider";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { AccessibleDialog } from "@/components/ui/dialog";
import { Input, Select } from "@/components/ui/form-primitives";
import { CommandPalette } from "@/components/layout/command-palette";
import { CopilotProvider } from "@/features/copilot/components/copilot-provider";
import { CopilotTrigger } from "@/features/copilot/components/copilot-trigger";
import { useCopilotStore } from "@/features/copilot/stores/copilot-store";
import { AuthGate } from "@/features/auth/auth-gate";
import {
  useAuthSessionQuery,
  useDashboardSummaryQuery,
  useHealthQuery,
  useHyperCoreSearchQuery,
  useLogoutMutation,
  useReadinessQuery,
  useTenderQuery,
  useTendersQuery,
} from "@/hooks/use-axiom";
import { AxiomApiError } from "@/lib/api-client";
import { cn } from "@/lib/utils";
import { useWorkspaceStore } from "@/stores/workspace-store";

export function WorkspaceShell({ children }: { children: React.ReactNode }) {
  const authSession = useAuthSessionQuery();

  if (authSession.isLoading) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[var(--axiom-bg-canvas)] text-xs text-[var(--axiom-text-secondary)]">
        Verifying session security context...
      </div>
    );
  }

  const authRequiredBlocked =
    (authSession.isSuccess &&
      authSession.data.auth_mode !== "disabled" &&
      !authSession.data.authenticated) ||
    (authSession.error instanceof AxiomApiError && authSession.error.status === 401);

  if (authRequiredBlocked) {
    return (
      <AuthGate
        deploymentMode={authSession.data?.deployment_mode ?? "hosted"}
        authMode={authSession.data?.auth_mode ?? "local_session"}
        allowSelfRegistration={authSession.data?.allow_self_registration ?? true}
      />
    );
  }

  return <AuthenticatedWorkspaceShell authSession={authSession}>{children}</AuthenticatedWorkspaceShell>;
}

function AuthenticatedWorkspaceShell({
  children,
  authSession,
}: {
  children: React.ReactNode;
  authSession: ReturnType<typeof useAuthSessionQuery>;
}) {
  const pathname = usePathname();
  const params = useParams<{ id?: string; pumpId?: string }>();
  const router = useRouter();
  const { theme, toggleTheme } = useAxiomTheme();
  const { panelMode, toggleOpen: toggleCopilot } = useCopilotStore();
  const { activeWorkspaceId, activeTenderId, setActiveTenderId, setActiveWorkspaceId } = useWorkspaceStore();

  const logoutMutation = useLogoutMutation();

  const routeTenderId = typeof params?.id === "string" ? params.id : null;
  const effectiveTenderId = routeTenderId ?? activeTenderId;

  React.useEffect(() => {
    if (routeTenderId && routeTenderId !== activeTenderId) {
      setActiveTenderId(routeTenderId);
    }
  }, [activeTenderId, routeTenderId, setActiveTenderId]);

  const [sidebarCollapsed, setSidebarCollapsed] = React.useState(false);
  const [mobileOpen, setMobileOpen] = React.useState(false);
  const [paletteOpen, setPaletteOpen] = React.useState(false);
  const [shortcutsOpen, setShortcutsOpen] = React.useState(false);
  const [notificationsOpen, setNotificationsOpen] = React.useState(false);

  const [searchInput, setSearchInput] = React.useState("");
  const [searchFocused, setSearchFocused] = React.useState(false);
  const trimmedSearch = searchInput.trim();

  const health = useHealthQuery();
  const readiness = useReadinessQuery();
  const dashboard = useDashboardSummaryQuery(activeWorkspaceId ?? undefined);
  const tenders = useTendersQuery(activeWorkspaceId ?? undefined);
  const matchingTenders = useTendersQuery(
    undefined,
    trimmedSearch.length >= 2 ? trimmedSearch : undefined
  );
  const activeTender = useTenderQuery(effectiveTenderId);
  const clauseSearch = useHyperCoreSearchQuery(effectiveTenderId, trimmedSearch);

  // Global keyboard shortcuts (Ctrl/Cmd+K palette, ? shortcuts)
  React.useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        setPaletteOpen((prev) => !prev);
        return;
      }
      const target = event.target as HTMLElement | null;
      const inEditable =
        target &&
        (target.tagName === "INPUT" ||
          target.tagName === "TEXTAREA" ||
          target.tagName === "SELECT" ||
          target.isContentEditable);
      if (inEditable) return;
      if (event.key === "?") {
        event.preventDefault();
        setShortcutsOpen(true);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  const primaryNav = [
    { href: "/dashboard", label: "Dashboard", icon: LayoutDashboard },
    { href: "/tenders", label: "Tender Packs", icon: FolderKanban },
    { href: "/tenders/new", label: "Upload Wizard", icon: Plus },
    { href: "/benchmarks", label: "Benchmarks", icon: BarChart3 },
    { href: "/workspace", label: "Workspaces", icon: Cpu },
    { href: "/settings/ai-providers", label: "AI Gateway", icon: ShieldCheck },
    { href: "/hypercore/ai-usage", label: "AI Usage", icon: BarChart3 },
    { href: "/settings", label: "Settings", icon: Settings },
    { href: "/docs", label: "Architecture Docs", icon: BookOpen },
  ];

  const breadcrumbs = React.useMemo(() => {
    const parts: Array<{ label: string; href: string }> = [
      { label: "Dashboard", href: "/dashboard" },
    ];
    if (pathname.startsWith("/tenders")) {
      parts.push({ label: "Tenders", href: "/tenders" });
      if (pathname === "/tenders/new") {
        parts.push({ label: "New Upload Wizard", href: "/tenders/new" });
      } else if (routeTenderId) {
        parts.push({
          label: activeTender.data?.title ?? `Tender ${routeTenderId.slice(0, 8)}`,
          href: `/tenders/${routeTenderId}`,
        });
        const seg = pathname.replace(`/tenders/${routeTenderId}`, "").replace(/^\//, "");
        if (seg) {
          const firstSeg = seg.split("/")[0] ?? seg;
          parts.push({
            label: firstSeg.charAt(0).toUpperCase() + firstSeg.slice(1).replace("-", " "),
            href: `/tenders/${routeTenderId}/${firstSeg}`,
          });
        }
      }
    } else if (pathname.startsWith("/benchmarks")) {
      parts.push({ label: "Benchmarks", href: "/benchmarks" });
    } else if (pathname.startsWith("/settings")) {
      parts.push({ label: "Settings", href: "/settings" });
      if (pathname !== "/settings") {
        const sub = pathname.replace("/settings/", "").replaceAll("-", " ");
        parts.push({
          label: sub.charAt(0).toUpperCase() + sub.slice(1),
          href: pathname,
        });
      }
    } else if (pathname.startsWith("/hypercore")) {
      parts.push({ label: "HyperCore", href: "/hypercore/ai-usage" });
      parts.push({ label: "AI Usage", href: "/hypercore/ai-usage" });
    } else if (pathname.startsWith("/workspace")) {
      parts.push({ label: "Workspaces", href: "/workspace" });
    } else if (pathname.startsWith("/docs")) {
      parts.push({ label: "Documentation", href: "/docs" });
    }
    return parts;
  }, [activeTender.data?.title, pathname, routeTenderId]);

  const backendOnline = health.isSuccess && health.data.status === "ok";
  const dbReady = readiness.isSuccess && readiness.data.database_ready;
  const activeJobCount = dashboard.data?.active_processing_jobs ?? 0;
  const recentJobs = dashboard.data?.recent_activity ?? [];

  const handleSelectTender = (nextId: string) => {
    if (!nextId) {
      setActiveTenderId(null);
      return;
    }
    setActiveTenderId(nextId);
    router.push(`/tenders/${nextId}`);
  };

  return (
    <div className="flex min-h-screen bg-[var(--axiom-bg-canvas)] text-[var(--axiom-text-primary)] lg:h-dvh lg:overflow-hidden">
      {/* Desktop Sidebar */}
      <aside
        aria-label="Workspace sidebar"
        className={cn(
          "hidden shrink-0 flex-col border-r border-[var(--axiom-border-subtle)] bg-[var(--axiom-bg-surface)] transition-all duration-200 lg:flex lg:h-full lg:overflow-y-auto",
          sidebarCollapsed ? "w-16" : "w-64"
        )}
      >
        <div className="flex h-14 items-center justify-between border-b border-[var(--axiom-border-subtle)] px-3">
          <Link href="/" className="flex items-center gap-2.5 overflow-hidden">
            <AxiomLogoMark />
            {!sidebarCollapsed ? (
              <div className="truncate">
                <div className="text-sm font-bold tracking-wider">AXIOM</div>
                <div className="text-[10px] text-[var(--axiom-text-muted)]">HyperCore Workbench</div>
              </div>
            ) : null}
          </Link>
          <button
            type="button"
            onClick={() => setSidebarCollapsed((c) => !c)}
            aria-label={sidebarCollapsed ? "Expand sidebar" : "Collapse sidebar"}
            className="rounded-md p-1.5 text-[var(--axiom-text-secondary)] hover:bg-[var(--axiom-bg-elevated)] hover:text-[var(--axiom-text-primary)]"
          >
            {sidebarCollapsed ? (
              <PanelLeftOpen className="h-4 w-4" />
            ) : (
              <PanelLeftClose className="h-4 w-4" />
            )}
          </button>
        </div>

        {!sidebarCollapsed ? (
          <div className="border-b border-[var(--axiom-border-subtle)] p-3">
            <label
              htmlFor="sidebar-tender-selector"
              className="mb-1.5 block text-[10px] font-semibold uppercase tracking-wider text-[var(--axiom-text-muted)]"
            >
              Active Tender
            </label>
            <Select
              id="sidebar-tender-selector"
              value={effectiveTenderId ?? ""}
              onChange={(e) => handleSelectTender(e.target.value)}
            >
              <option value="">Select a tender pack...</option>
              {(tenders.data?.items ?? []).map((t) => (
                <option key={t.id} value={t.id}>
                  {t.title} ({t.status})
                </option>
              ))}
            </Select>
          </div>
        ) : null}

        <nav aria-label="Primary navigation" className="flex-1 space-y-1 p-2.5">
          {primaryNav.map((item) => {
            const Icon = item.icon;
            const active =
              item.href === "/tenders"
                ? pathname === "/tenders"
                : pathname === item.href || pathname.startsWith(`${item.href}/`);
            return (
              <Link
                key={item.href}
                href={item.href}
                title={item.label}
                className={cn(
                  "flex items-center gap-2.5 rounded-md px-2.5 py-2 text-xs font-medium transition-colors",
                  active
                    ? "bg-[var(--axiom-accent-primary-tint)] text-[var(--axiom-accent-primary)]"
                    : "text-[var(--axiom-text-secondary)] hover:bg-[var(--axiom-bg-elevated)] hover:text-[var(--axiom-text-primary)]"
                )}
              >
                <Icon className="h-4 w-4 shrink-0" />
                {!sidebarCollapsed ? <span>{item.label}</span> : null}
              </Link>
            );
          })}
        </nav>

        {!sidebarCollapsed ? (
          <div className="space-y-2 border-t border-[var(--axiom-border-subtle)] p-3 text-xs">
            <div className="flex items-center justify-between">
              <span className="text-[var(--axiom-text-muted)]">Backend</span>
              <Badge variant={backendOnline ? "healthy" : "critical"}>
                {backendOnline ? "Online" : "Offline"}
              </Badge>
            </div>
            <div className="flex items-center justify-between">
              <span className="text-[var(--axiom-text-muted)]">Database</span>
              <Badge variant={dbReady ? "info" : "warning"}>
                {dbReady ? "SQLite WAL" : "Degraded"}
              </Badge>
            </div>
            <div className="flex items-center justify-between">
              <span className="text-[var(--axiom-text-muted)]">Security</span>
              <Badge variant={authSession.data?.is_local_single_user ? "default" : "healthy"}>
                <ShieldCheck className="mr-1 h-3 w-3" />
                {authSession.data?.is_local_single_user ? "Loopback Local" : "Authenticated"}
              </Badge>
            </div>
            {authSession.data?.authenticated && !authSession.data.is_local_single_user ? (
              <div className="flex items-center justify-between gap-2 border-t border-[var(--axiom-border-subtle)] pt-2">
                <span className="truncate text-[11px] text-[var(--axiom-text-secondary)]">
                  {authSession.data.user?.email || authSession.data.user?.display_name}
                </span>
                <button
                  type="button"
                  onClick={() => {
                    setActiveWorkspaceId(null);
                    setActiveTenderId(null);
                    void logoutMutation.mutateAsync();
                  }}
                  className="inline-flex shrink-0 items-center gap-1 rounded px-1.5 py-0.5 text-[11px] font-medium text-[var(--axiom-status-critical)] hover:bg-[var(--axiom-bg-elevated)]"
                >
                  <LogOut className="h-3 w-3" />
                  Sign Out
                </button>
              </div>
            ) : null}
          </div>
        ) : null}
      </aside>

      {/* Mobile Drawer */}
      {mobileOpen ? (
        <div
          className="fixed inset-0 z-50 flex bg-[var(--axiom-bg-overlay)] lg:hidden"
          onClick={(e) => {
            if (e.target === e.currentTarget) setMobileOpen(false);
          }}
        >
          <div className="flex h-full w-72 flex-col border-r border-[var(--axiom-border-strong)] bg-[var(--axiom-bg-surface)] p-4">
            <div className="mb-4 flex items-center justify-between">
              <Link href="/" onClick={() => setMobileOpen(false)} className="flex items-center gap-2">
                <AxiomLogoMark />
                <span className="text-sm font-bold">AXIOM</span>
              </Link>
              <button
                type="button"
                onClick={() => setMobileOpen(false)}
                aria-label="Close navigation menu"
                className="rounded-md p-1.5 text-[var(--axiom-text-secondary)] hover:bg-[var(--axiom-bg-elevated)]"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <div className="mb-4">
              <Select
                aria-label="Select active tender"
                value={effectiveTenderId ?? ""}
                onChange={(e) => {
                  setMobileOpen(false);
                  handleSelectTender(e.target.value);
                }}
              >
                <option value="">Select tender pack...</option>
                {(tenders.data?.items ?? []).map((t) => (
                  <option key={t.id} value={t.id}>
                    {t.title}
                  </option>
                ))}
              </Select>
            </div>
            <nav className="space-y-1">
              {primaryNav.map((item) => {
                const Icon = item.icon;
                return (
                  <Link
                    key={item.href}
                    href={item.href}
                    onClick={() => setMobileOpen(false)}
                    className="flex items-center gap-2.5 rounded-md px-3 py-2 text-sm text-[var(--axiom-text-secondary)] hover:bg-[var(--axiom-bg-elevated)] hover:text-[var(--axiom-text-primary)]"
                  >
                    <Icon className="h-4 w-4" />
                    {item.label}
                  </Link>
                );
              })}
            </nav>
          </div>
        </div>
      ) : null}

      {/* Main Content Frame */}
      <div className="flex min-h-0 min-w-0 flex-1 flex-col lg:h-full">
        <header className="sticky top-0 z-30 shrink-0 border-b border-[var(--axiom-border-subtle)] bg-[var(--axiom-bg-surface)]/95 backdrop-blur">
          <div className="flex flex-wrap items-center justify-between gap-3 px-4 py-2.5 sm:px-6">
            <div className="flex items-center gap-2 min-w-0">
              <button
                type="button"
                onClick={() => setMobileOpen(true)}
                aria-label="Open navigation menu"
                className="rounded-md p-1.5 text-[var(--axiom-text-secondary)] hover:bg-[var(--axiom-bg-elevated)] lg:hidden"
              >
                <Menu className="h-5 w-5" />
              </button>

              <nav aria-label="Breadcrumb" className="flex flex-wrap items-center gap-1 text-xs">
                {breadcrumbs.map((crumb, idx) => (
                  <React.Fragment key={`${crumb.href}-${idx}`}>
                    {idx > 0 ? (
                      <ChevronRight className="h-3.5 w-3.5 text-[var(--axiom-text-muted)]" />
                    ) : null}
                    <Link
                      href={crumb.href}
                      className={cn(
                        "truncate max-w-[180px] rounded px-1 py-0.5 hover:bg-[var(--axiom-bg-elevated)]",
                        idx === breadcrumbs.length - 1
                          ? "font-semibold text-[var(--axiom-text-primary)]"
                          : "text-[var(--axiom-text-secondary)]"
                      )}
                    >
                      {crumb.label}
                    </Link>
                  </React.Fragment>
                ))}
              </nav>
            </div>

            <div className="flex flex-1 items-center justify-end gap-2">
              {/* Backend-backed Global Search */}
              <div className="relative w-full max-w-xs hidden sm:block">
                <Search className="pointer-events-none absolute left-2.5 top-2.5 h-4 w-4 text-[var(--axiom-text-muted)]" />
                <Input
                  value={searchInput}
                  onChange={(e) => setSearchInput(e.target.value)}
                  onFocus={() => setSearchFocused(true)}
                  onBlur={() => window.setTimeout(() => setSearchFocused(false), 180)}
                  placeholder={
                    effectiveTenderId
                      ? "Search tenders & FTS5 clauses..."
                      : "Search tender packs..."
                  }
                  className="pl-8 text-xs"
                  aria-label="Global tender and clause search"
                />
                {searchFocused && trimmedSearch.length >= 2 ? (
                  <div className="absolute right-0 top-10 z-50 w-96 rounded-lg border border-[var(--axiom-border-strong)] bg-[var(--axiom-bg-surface)] p-2 shadow-[var(--axiom-shadow-lg)]">
                    <div className="mb-1 px-2 text-[10px] font-semibold uppercase tracking-wider text-[var(--axiom-text-muted)]">
                      Tenders
                    </div>
                    {(matchingTenders.data?.items ?? []).slice(0, 4).map((t) => (
                      <Link
                        key={t.id}
                        href={`/tenders/${t.id}`}
                        onClick={() => setSearchInput("")}
                        className="block rounded px-2 py-1.5 text-xs hover:bg-[var(--axiom-bg-elevated)]"
                      >
                        <div className="font-medium text-[var(--axiom-text-primary)]">{t.title}</div>
                        <div className="text-[10px] text-[var(--axiom-text-muted)]">
                          {t.tender_reference || "No ref"} · {t.status}
                        </div>
                      </Link>
                    ))}
                    {effectiveTenderId && (clauseSearch.data?.hits ?? []).length > 0 ? (
                      <>
                        <div className="mt-2 mb-1 border-t border-[var(--axiom-border-subtle)] px-2 pt-2 text-[10px] font-semibold uppercase tracking-wider text-[var(--axiom-text-muted)]">
                          Clauses & Requirements (HyperCore FTS5)
                        </div>
                        {(clauseSearch.data?.hits ?? []).slice(0, 5).map((hit) => (
                          <Link
                            key={`${hit.item_kind}-${hit.item_id}`}
                            href={`/tenders/${effectiveTenderId}/evidence?doc=${encodeURIComponent(hit.document_id)}`}
                            onClick={() => setSearchInput("")}
                            className="block rounded px-2 py-1.5 text-xs hover:bg-[var(--axiom-bg-elevated)]"
                          >
                            <div className="font-medium text-[var(--axiom-accent-secondary)]">
                              {hit.title_or_param} ({hit.item_kind})
                            </div>
                            <div className="truncate text-[11px] text-[var(--axiom-text-secondary)]">
                              {hit.snippet}
                            </div>
                          </Link>
                        ))}
                      </>
                    ) : null}
                    {(matchingTenders.data?.items ?? []).length === 0 &&
                    (clauseSearch.data?.hits ?? []).length === 0 ? (
                      <p className="px-2 py-3 text-xs text-[var(--axiom-text-muted)]">
                        No matching tender or indexed clause results.
                      </p>
                    ) : null}
                  </div>
                ) : null}
              </div>

              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => setPaletteOpen(true)}
                className="hidden md:inline-flex gap-1.5 text-xs"
                aria-label="Open command palette"
              >
                <Command className="h-3.5 w-3.5" />
                <span>Palette</span>
                <kbd className="rounded bg-[var(--axiom-bg-elevated)] px-1 text-[10px] text-[var(--axiom-text-muted)]">
                  Ctrl+K
                </kbd>
              </Button>

              {/* Live Processing Notifications */}
              <div className="relative">
                <Button
                  type="button"
                  variant="ghost"
                  size="icon"
                  onClick={() => setNotificationsOpen((prev) => !prev)}
                  aria-label="Processing notifications"
                  className="relative"
                >
                  <Bell className="h-4 w-4" />
                  {activeJobCount > 0 ? (
                    <span className="absolute right-1.5 top-1.5 h-2 w-2 rounded-full bg-[var(--axiom-accent-secondary)]" />
                  ) : null}
                </Button>
                {notificationsOpen ? (
                  <div className="absolute right-0 top-10 z-50 w-80 rounded-lg border border-[var(--axiom-border-strong)] bg-[var(--axiom-bg-surface)] p-3 shadow-[var(--axiom-shadow-lg)]">
                    <div className="mb-2 flex items-center justify-between">
                      <span className="text-xs font-semibold">Processing Activity</span>
                      <button
                        type="button"
                        onClick={() => setNotificationsOpen(false)}
                        className="text-xs text-[var(--axiom-text-muted)] hover:text-[var(--axiom-text-primary)]"
                      >
                        Close
                      </button>
                    </div>
                    {recentJobs.length === 0 ? (
                      <p className="py-3 text-xs text-[var(--axiom-text-muted)]">
                        No processing jobs recorded yet.
                      </p>
                    ) : (
                      <div className="space-y-2 max-h-64 overflow-y-auto">
                        {recentJobs.slice(0, 6).map((j) => (
                          <Link
                            key={j.job_id}
                            href={`/tenders/${j.tender_pack_id}/processing`}
                            onClick={() => setNotificationsOpen(false)}
                            className="block rounded-md border border-[var(--axiom-border-subtle)] p-2 text-xs hover:bg-[var(--axiom-bg-elevated)]"
                          >
                            <div className="flex items-center justify-between gap-2">
                              <span className="truncate font-medium">{j.tender_title}</span>
                              <Badge
                                variant={
                                  j.status === "completed"
                                    ? "healthy"
                                    : j.status === "running"
                                    ? "info"
                                    : j.status === "failed"
                                    ? "critical"
                                    : "warning"
                                }
                              >
                                {j.status}
                              </Badge>
                            </div>
                            <div className="mt-1 flex justify-between text-[10px] text-[var(--axiom-text-muted)]">
                              <span>Stage: {j.current_stage}</span>
                              <span className="tabular-nums-engineering">
                                {Math.round(j.progress_pct)}%
                              </span>
                            </div>
                          </Link>
                        ))}
                      </div>
                    )}
                  </div>
                ) : null}
              </div>

              <Button
                type="button"
                variant="ghost"
                size="icon"
                onClick={() => setShortcutsOpen(true)}
                aria-label="Keyboard shortcuts"
              >
                <HelpCircle className="h-4 w-4" />
              </Button>

              <Button
                type="button"
                variant="ghost"
                size="icon"
                onClick={toggleTheme}
                aria-label="Toggle color theme"
              >
                {theme === "dark" ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
              </Button>

              <Button variant="ghost" size="icon" asChild aria-label="Workspace settings">
                <Link href="/settings">
                  <Settings className="h-4 w-4" />
                </Link>
              </Button>

              <CopilotTrigger isOpen={panelMode !== "collapsed"} onClick={toggleCopilot} />
            </div>
          </div>
        </header>

        <CopilotProvider>
          <main className="mx-auto w-full max-w-7xl flex-1 px-4 py-6 sm:px-6">{children}</main>
        </CopilotProvider>
      </div>

      <CommandPalette
        open={paletteOpen}
        onClose={() => setPaletteOpen(false)}
        activeTenderId={effectiveTenderId}
      />

      <AccessibleDialog
        open={shortcutsOpen}
        onClose={() => setShortcutsOpen(false)}
        title="Workspace Keyboard Shortcuts"
        description="Keyboard navigation across tenders, evidence, and command actions."
      >
        <div className="space-y-2 text-xs">
          <div className="flex items-center justify-between rounded-md border border-[var(--axiom-border-subtle)] px-3 py-2">
            <span>Open Command Palette</span>
            <kbd className="rounded bg-[var(--axiom-bg-elevated)] px-2 py-0.5 font-mono">
              Ctrl + K / Cmd + K
            </kbd>
          </div>
          <div className="flex items-center justify-between rounded-md border border-[var(--axiom-border-subtle)] px-3 py-2">
            <span>Show Keyboard Shortcuts</span>
            <kbd className="rounded bg-[var(--axiom-bg-elevated)] px-2 py-0.5 font-mono">?</kbd>
          </div>
          <div className="flex items-center justify-between rounded-md border border-[var(--axiom-border-subtle)] px-3 py-2">
            <span>Navigate Lists &amp; Modals</span>
            <kbd className="rounded bg-[var(--axiom-bg-elevated)] px-2 py-0.5 font-mono">
              ↑ / ↓ / Enter / Esc
            </kbd>
          </div>
        </div>
      </AccessibleDialog>
    </div>
  );
}
