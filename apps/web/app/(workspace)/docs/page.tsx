import Link from "next/link";
import { Cpu, FileCheck2, Gauge, ShieldCheck } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";

export default function DocumentationPage() {
  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div className="space-y-1">
          <h1 className="text-xl font-bold tracking-tight text-[var(--axiom-text-primary)]">
            AXIOM Architecture &amp; Operator Reference
          </h1>
          <p className="text-sm text-[var(--axiom-text-secondary)]">
            System architecture, Zero-Loss invariants, Engineering Proof rules, and HyperCore APIs.
          </p>
        </div>
        <div className="flex gap-2">
          <Button variant="outline" size="sm" asChild>
            <Link href="/dashboard">Dashboard</Link>
          </Button>
          <Button size="sm" asChild>
            <Link href="/tenders/new">Upload Tender</Link>
          </Button>
        </div>
      </div>

      <div className="grid gap-4 md:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-base">
              <FileCheck2 className="h-4 w-4 text-[var(--axiom-accent-secondary)]" />
              Zero-Loss Self-Reconciliation
            </CardTitle>
            <CardDescription>Conservation, residual extraction &amp; reverse checks</CardDescription>
          </CardHeader>
          <CardContent className="space-y-2 text-xs text-[var(--axiom-text-secondary)]">
            <p>
              Every ingested fragment receives an explicit conservation disposition paired with a
              span-level semantic coverage mask so omitted phrases inside partially parsed clauses
              are surfaced rather than silently discarded.
            </p>
            <p>
              Supported requirements must carry verified fragment pointers and survive structured
              reverse reconstruction comparison.
            </p>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-base">
              <Cpu className="h-4 w-4 text-[var(--axiom-accent-primary)]" />
              Deterministic Feasibility &amp; Compliance
            </CardTitle>
            <CardDescription>Pint/Decimal physics, Z3 conflict cores &amp; 3-valued ASTs</CardDescription>
          </CardHeader>
          <CardContent className="space-y-2 text-xs text-[var(--axiom-text-secondary)]">
            <p>
              Hydraulic/shaft power checks and unit normalizations execute via controlled Pint and
              Decimal arithmetic alongside Z3 subset-minimal conflict isolation.
            </p>
            <p>
              Commercial and eligibility trees preserve disjunctions (OR) and return Unknown
              whenever bidder capability data is missing.
            </p>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-base">
              <Gauge className="h-4 w-4 text-[var(--axiom-accent-secondary)]" />
              HyperCore Execution &amp; API Surface
            </CardTitle>
            <CardDescription>DAG scheduling, FTS5 indexing &amp; incremental recompilation</CardDescription>
          </CardHeader>
          <CardContent className="space-y-2 text-xs text-[var(--axiom-text-secondary)]">
            <p>
              Core endpoints expose{" "}
              <code className="text-[var(--axiom-text-primary)]">/api/v1/tenders/&#123;id&#125;/zero-loss/report</code>,{" "}
              <code className="text-[var(--axiom-text-primary)]">/engineering/report</code>,{" "}
              <code className="text-[var(--axiom-text-primary)]">/compliance/report</code>,{" "}
              <code className="text-[var(--axiom-text-primary)]">/hypercore/metrics</code>,{" "}
              <code className="text-[var(--axiom-text-primary)]">/hypercore/search</code>, and{" "}
              <code className="text-[var(--axiom-text-primary)]">/exports/excel|pdf|json</code>.
            </p>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-base">
              <ShieldCheck className="h-4 w-4 text-[var(--axiom-status-healthy)]" />
              Untrusted Data &amp; Provider Controls
            </CardTitle>
            <CardDescription>Local defaults and explicit external escalation gating</CardDescription>
          </CardHeader>
          <CardContent className="space-y-2 text-xs text-[var(--axiom-text-secondary)]">
            <p>
              Uploaded documents undergo magic-byte validation, archive traversal/bomb guards, and
              prompt-injection isolation. Runtime defaults to deterministic local rules unless
              explicit external AI authorization is enabled.
            </p>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
