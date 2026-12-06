"use client";

import * as React from "react";
import Link from "next/link";
import { Menu, Moon, Sun, X, ArrowUpRight } from "lucide-react";
import { useAxiomTheme } from "@/components/providers/theme-provider";
import { AxiomLogoMark } from "@/components/marketing/motion-primitives";

const NAV_LINKS = [
  { href: "/#product-preview", label: "Product" },
  { href: "/#how-it-works", label: "How it works" },
  { href: "/#innovations", label: "Innovations" },
  { href: "/#hypercore", label: "Architecture" },
  { href: "/#security", label: "Security" },
  { href: "/docs", label: "Documentation" },
] as const;

export function MarketingNavbar() {
  const { theme, toggleTheme } = useAxiomTheme();
  const [drawerOpen, setDrawerOpen] = React.useState(false);

  React.useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") setDrawerOpen(false);
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  return (
    <header
      className="sticky top-0 z-40 border-b backdrop-blur-md"
      style={{
        backgroundColor: "var(--axiom-bg-overlay)",
        borderColor: "var(--axiom-border-subtle)",
      }}
    >
      <div className="mx-auto flex max-w-7xl items-center justify-between px-4 py-3 sm:px-6 lg:px-8">
        <Link href="/" className="flex items-center gap-2.5 rounded-md px-1 py-0.5">
          <AxiomLogoMark className="h-8 w-8 shrink-0" />
          <div className="leading-tight">
            <span
              className="block text-sm font-bold tracking-wider"
              style={{ color: "var(--axiom-text-primary)" }}
            >
              AXIOM
            </span>
            <span
              className="hidden text-[11px] sm:block"
              style={{ color: "var(--axiom-text-muted)" }}
            >
              Zero-Loss Tender Intelligence
            </span>
          </div>
        </Link>

        <nav aria-label="Primary" className="hidden items-center gap-1 lg:flex">
          {NAV_LINKS.map((item) => (
            <Link
              key={item.href}
              href={item.href}
              className="rounded-md px-3 py-1.5 text-sm font-medium transition-colors hover:opacity-100"
              style={{ color: "var(--axiom-text-secondary)" }}
            >
              {item.label}
            </Link>
          ))}
        </nav>

        <div className="hidden items-center gap-2.5 lg:flex">
          <button
            type="button"
            onClick={toggleTheme}
            aria-label={theme === "dark" ? "Switch to light mode" : "Switch to dark mode"}
            className="inline-flex h-9 w-9 items-center justify-center rounded-md border transition-colors"
            style={{
              backgroundColor: "var(--axiom-bg-surface)",
              borderColor: "var(--axiom-border-subtle)",
              color: "var(--axiom-text-secondary)",
            }}
          >
            {theme === "dark" ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
          </button>

          <Link
            href="/workspace"
            className="inline-flex items-center gap-1.5 rounded-md px-4 py-2 text-sm font-semibold text-white transition-colors"
            style={{ backgroundColor: "var(--axiom-accent-primary)" }}
          >
            <span>Launch AXIOM</span>
            <ArrowUpRight className="h-4 w-4" />
          </Link>
        </div>

        <div className="flex items-center gap-2 lg:hidden">
          <button
            type="button"
            onClick={toggleTheme}
            aria-label={theme === "dark" ? "Switch to light mode" : "Switch to dark mode"}
            className="inline-flex h-9 w-9 items-center justify-center rounded-md border"
            style={{
              backgroundColor: "var(--axiom-bg-surface)",
              borderColor: "var(--axiom-border-subtle)",
              color: "var(--axiom-text-secondary)",
            }}
          >
            {theme === "dark" ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
          </button>
          <button
            type="button"
            aria-label="Open navigation menu"
            aria-expanded={drawerOpen}
            aria-controls="mobile-nav-drawer"
            onClick={() => setDrawerOpen((prev) => !prev)}
            className="inline-flex h-9 w-9 items-center justify-center rounded-md border"
            style={{
              backgroundColor: "var(--axiom-bg-surface)",
              borderColor: "var(--axiom-border-subtle)",
              color: "var(--axiom-text-primary)",
            }}
          >
            {drawerOpen ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}
          </button>
        </div>
      </div>

      {drawerOpen ? (
        <div
          id="mobile-nav-drawer"
          className="border-t px-4 py-4 lg:hidden"
          style={{
            backgroundColor: "var(--axiom-bg-surface)",
            borderColor: "var(--axiom-border-subtle)",
          }}
        >
          <nav aria-label="Mobile Navigation" className="flex flex-col gap-1">
            {NAV_LINKS.map((item) => (
              <Link
                key={item.href}
                href={item.href}
                onClick={() => setDrawerOpen(false)}
                className="rounded-md px-3 py-2.5 text-sm font-medium"
                style={{ color: "var(--axiom-text-primary)" }}
              >
                {item.label}
              </Link>
            ))}
            <div className="mt-3 border-t pt-3" style={{ borderColor: "var(--axiom-border-subtle)" }}>
              <Link
                href="/workspace"
                onClick={() => setDrawerOpen(false)}
                className="flex w-full items-center justify-center gap-1.5 rounded-md px-4 py-2.5 text-sm font-semibold text-white"
                style={{ backgroundColor: "var(--axiom-accent-primary)" }}
              >
                <span>Launch AXIOM</span>
                <ArrowUpRight className="h-4 w-4" />
              </Link>
            </div>
          </nav>
        </div>
      ) : null}
    </header>
  );
}
