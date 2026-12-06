"use client";

import * as React from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { ArrowLeft, Download, Play } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { TenderSubnav } from "@/components/layout/tender-subnav";
import { useTenderQuery } from "@/hooks/use-axiom";

export default function TenderWorkspaceLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  const params = useParams<{ id: string }>();
  const tenderId = params?.id ?? "";
  const tender = useTenderQuery(tenderId);
  const t = tender.data;

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-start justify-between gap-4 rounded-lg border border-[var(--axiom-border-subtle)] bg-[var(--axiom-bg-surface)] p-4">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <Link
              href="/tenders"
              className="inline-flex items-center gap-1 text-xs text-[var(--axiom-text-secondary)] hover:text-[var(--axiom-text-primary)]"
            >
              <ArrowLeft className="h-3.5 w-3.5" />
              All Tenders
            </Link>
            {t?.tender_reference ? (
              <Badge variant="default" className="tabular-nums-engineering">
                Ref: {t.tender_reference}
              </Badge>
            ) : null}
            {t?.processing_profile ? (
              <Badge variant="info">Profile: {t.processing_profile}</Badge>
            ) : null}
            {t?.status ? (
              <Badge
                variant={
                  t.status === "extracted" || t.status === "ingested"
                    ? "healthy"
                    : t.status.includes("failed")
                    ? "critical"
                    : "warning"
                }
              >
                {t.status}
              </Badge>
            ) : null}
          </div>
          <h1 className="text-xl font-bold tracking-tight text-[var(--axiom-text-primary)]">
            {t?.title ?? `Tender ${tenderId.slice(0, 8)}`}
          </h1>
          <p className="text-xs text-[var(--axiom-text-secondary)]">
            {t?.client_name ? `Client: ${t.client_name} · ` : ""}
            Currency: {t?.currency ?? "USD"} · Documents: {t?.document_count ?? 0}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Button variant="outline" size="sm" asChild>
            <Link href={`/tenders/${tenderId}/processing`}>
              <Play className="h-3.5 w-3.5" />
              Processing Monitor
            </Link>
          </Button>
          <Button size="sm" asChild>
            <Link href={`/tenders/${tenderId}/export`}>
              <Download className="h-3.5 w-3.5" />
              Export Package
            </Link>
          </Button>
        </div>
      </div>

      <TenderSubnav tenderId={tenderId} />

      <div>{children}</div>
    </div>
  );
}
