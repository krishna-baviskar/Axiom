"use client";

import * as React from "react";
import Link from "next/link";
import { Building2, CheckSquare, FileSearch, Save, ShieldCheck, Sparkles } from "lucide-react";
import { usePageContext } from "@/features/copilot/hooks/use-page-context";
import { useSelectionContext } from "@/features/copilot/hooks/use-selection-context";
import { useToast } from "@/components/providers/toast-provider";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Alert } from "@/components/ui/feedback";
import { Input, Label, Select } from "@/components/ui/form-primitives";
import { PanelLoadingSkeleton } from "@/components/common/loading-states";
import {
  useCommercialQuery,
  useComplianceReportQuery,
  useManufacturerProfileQuery,
  useUpsertManufacturerProfileMutation,
} from "@/hooks/use-axiom";

interface AstNode {
  node_type?: string;
  operator?: string;
  children?: AstNode[];
  label?: string;
  threshold_value?: number | string | null;
  unit?: string | null;
  required_document?: string | null;
  exemption_condition?: AstNode | null;
}

function AstTreeViewer({ node, depth = 0 }: { node: AstNode; depth?: number }) {
  if (!node) return null;
  const ntype = node.node_type ?? "clause";
  if (Array.isArray(node.children) && node.children.length > 0) {
    return (
      <div
        className="space-y-1.5 border-l-2 border-[var(--axiom-accent-primary)]/40 pl-3"
        style={{ marginLeft: depth * 4 }}
      >
        <Badge variant="info">{String(node.operator ?? ntype).toUpperCase()}</Badge>
        {node.children.map((child, idx) => (
          <AstTreeViewer key={idx} node={child} depth={depth + 1} />
        ))}
      </div>
    );
  }
  return (
    <div className="rounded bg-[var(--axiom-bg-canvas)] px-2.5 py-1.5 text-[11px] text-[var(--axiom-text-secondary)]">
      <strong className="text-[var(--axiom-text-primary)]">{node.label ?? ntype}</strong>
      {node.threshold_value != null ? ` · threshold: ${node.threshold_value} ${node.unit ?? ""}` : ""}
      {node.required_document ? ` · doc: ${node.required_document}` : ""}
    </div>
  );
}

const CRIT_ORDER: Record<string, number> = {
  dealbreaker: 0,
  critical: 1,
  high: 2,
  medium: 3,
  low: 4,
};

export function ComplianceCenterView({ tenderId }: { tenderId: string }) {
  const { pushToast } = useToast();
  const { askCopilotAbout } = useSelectionContext();
  const report = useComplianceReportQuery(tenderId);
  const commercial = useCommercialQuery(tenderId);
  const profile = useManufacturerProfileQuery(tenderId);
  const upsertProfile = useUpsertManufacturerProfileMutation(tenderId);

  const [categoryFilter, setCategoryFilter] = React.useState("all");
  const [critFilter, setCritFilter] = React.useState("all");
  const [statusFilter, setStatusFilter] = React.useState("all");
  const [partyFilter, setPartyFilter] = React.useState("all");
  const [deadlineFilter, setDeadlineFilter] = React.useState<"all" | "with_deadline" | "none">("all");
  usePageContext({
    pageType: "compliance",
    activeFilters: { categoryFilter, critFilter, statusFilter, partyFilter, deadlineFilter },
  });

  // Manufacturer profile state
  const [companyName, setCompanyName] = React.useState("");
  const [turnoverUsd, setTurnoverUsd] = React.useState("");
  const [netWorthUsd, setNetWorthUsd] = React.useState("");
  const [certificationsCsv, setCertificationsCsv] = React.useState("");
  const [docsCsv, setDocsCsv] = React.useState("");
  const [projName, setProjName] = React.useState("");
  const [projValueUsd, setProjValueUsd] = React.useState("");
  const [projYear, setProjYear] = React.useState("");
  const [bidSecurityReady, setBidSecurityReady] = React.useState<string>("unknown");
  const [msmeExempt, setMsmeExempt] = React.useState<string>("unknown");

  React.useEffect(() => {
    const p = profile.data;
    if (!p || !p.profile_present) return;
    setCompanyName(p.company_name ?? "");
    setTurnoverUsd(p.average_annual_turnover_usd != null ? String(p.average_annual_turnover_usd) : "");
    setNetWorthUsd(p.net_worth_usd != null ? String(p.net_worth_usd) : "");
    setCertificationsCsv((p.certifications ?? []).join(", "));
    setDocsCsv((p.available_documents ?? []).join(", "));
    setBidSecurityReady(
      p.bid_security_ready === true ? "true" : p.bid_security_ready === false ? "false" : "unknown"
    );
    setMsmeExempt(
      p.msme_or_exempt_status === true ? "true" : p.msme_or_exempt_status === false ? "false" : "unknown"
    );
    const first = p.completed_projects?.[0];
    if (first) {
      setProjName(first.project_name);
      setProjValueUsd(String(first.value_usd));
      setProjYear(first.completion_year != null ? String(first.completion_year) : "");
    }
  }, [profile.data]);

  const handleSaveProfile = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await upsertProfile.mutateAsync({
        company_name: companyName.trim() || null,
        average_annual_turnover_usd: turnoverUsd.trim() ? Number(turnoverUsd) : null,
        net_worth_usd: netWorthUsd.trim() ? Number(netWorthUsd) : null,
        certifications: certificationsCsv
          .split(",")
          .map((s) => s.trim())
          .filter(Boolean),
        completed_projects:
          projName.trim() && projValueUsd.trim()
            ? [
                {
                  project_name: projName.trim(),
                  value_usd: Number(projValueUsd),
                  completion_year: projYear.trim() ? Number(projYear) : null,
                  pump_family: null,
                  scope_summary: "Bidder capability entry",
                },
              ]
            : [],
        approved_authorities: [],
        available_documents: docsCsv
          .split(",")
          .map((s) => s.trim())
          .filter(Boolean),
        bid_security_ready:
          bidSecurityReady === "true" ? true : bidSecurityReady === "false" ? false : null,
        msme_or_exempt_status:
          msmeExempt === "true" ? true : msmeExempt === "false" ? false : null,
        is_joint_venture: false,
        custom_qualifications: {},
      });
      pushToast({
        variant: "healthy",
        title: "Manufacturer Profile Saved",
        description: "Three-valued eligibility ASTs recomputed cleanly.",
      });
    } catch (err) {
      pushToast({
        variant: "critical",
        title: "Profile Update Failed",
        description: err instanceof Error ? err.message : "Server error",
      });
    }
  };

  if (report.isLoading || commercial.isLoading) {
    return <PanelLoadingSkeleton rows={6} />;
  }

  if (report.isError) {
    return (
      <Alert variant="critical" title="Failed to Load Compliance Report">
        {report.error instanceof Error ? report.error.message : "Error"}
      </Alert>
    );
  }

  const r = report.data;
  if (!r) return null;

  const evaluationByConditionId = new Map<string, Record<string, unknown>>();
  for (const item of r.eligibility_items) {
    const cid = String(item.condition_id ?? "");
    if (cid) evaluationByConditionId.set(cid, item);
  }

  const rawConditions = commercial.data?.items ?? [];
  const categories = Array.from(new Set(rawConditions.map((c) => c.parameter_key)));
  const parties = Array.from(
    new Set(
      rawConditions
        .map((c) => String((c.logic_group_json as Record<string, unknown>)?.responsible_party ?? "Bidder"))
        .filter(Boolean)
    )
  );

  const sortedFilteredConditions = rawConditions
    .filter((c) => {
      const lg = (c.logic_group_json ?? {}) as Record<string, unknown>;
      const crit = String(lg.criticality ?? "medium").toLowerCase();
      const party = String(lg.responsible_party ?? "Bidder");
      const deadline = lg.deadline ? String(lg.deadline) : "";
      const evalInfo = evaluationByConditionId.get(c.id);
      const evalStatus = String(evalInfo?.status ?? "unknown");

      if (categoryFilter !== "all" && c.parameter_key !== categoryFilter) return false;
      if (critFilter !== "all" && crit !== critFilter) return false;
      if (statusFilter !== "all" && evalStatus !== statusFilter) return false;
      if (partyFilter !== "all" && party !== partyFilter) return false;
      if (deadlineFilter === "with_deadline" && !deadline) return false;
      if (deadlineFilter === "none" && deadline) return false;
      return true;
    })
    .sort((a, b) => {
      const ca = String((a.logic_group_json as Record<string, unknown>)?.criticality ?? "medium").toLowerCase();
      const cb = String((b.logic_group_json as Record<string, unknown>)?.criticality ?? "medium").toLowerCase();
      return (CRIT_ORDER[ca] ?? 9) - (CRIT_ORDER[cb] ?? 9);
    });

  const checklistItems = Array.isArray(r.checklist?.items)
    ? (r.checklist.items as Array<Record<string, unknown>>)
    : [];

  return (
    <div className="space-y-6">
      {/* Three-Valued Summary Banner */}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Card>
          <CardHeader className="pb-2">
            <CardDescription>Overall Gate Status</CardDescription>
            <CardTitle className="text-lg capitalize">
              {r.overall_eligibility_status.replaceAll("_", " ")}
            </CardTitle>
          </CardHeader>
          <CardContent className="text-xs text-[var(--axiom-text-muted)]">
            Profile provided: {r.profile_present ? "Yes" : "No (unknown preserved)"}
          </CardContent>
        </Card>
        <Card>
          <CardHeader className="pb-2">
            <CardDescription>Satisfied Clauses</CardDescription>
            <CardTitle className="tabular-nums-engineering text-2xl text-[var(--axiom-status-healthy)]">
              {r.satisfied_count}
            </CardTitle>
          </CardHeader>
          <CardContent className="text-xs text-[var(--axiom-text-muted)]">
            Verified against bidder profile
          </CardContent>
        </Card>
        <Card>
          <CardHeader className="pb-2">
            <CardDescription>Unsatisfied / Blockers</CardDescription>
            <CardTitle className="tabular-nums-engineering text-2xl text-[var(--axiom-status-critical)]">
              {r.unsatisfied_count}
            </CardTitle>
          </CardHeader>
          <CardContent className="text-xs text-[var(--axiom-text-muted)]">
            {r.dealbreaker_count} dealbreaker risk(s)
          </CardContent>
        </Card>
        <Card>
          <CardHeader className="pb-2">
            <CardDescription>Unknown (Missing Info)</CardDescription>
            <CardTitle className="tabular-nums-engineering text-2xl text-[var(--axiom-status-warning)]">
              {r.unknown_count}
            </CardTitle>
          </CardHeader>
          <CardContent className="text-xs text-[var(--axiom-text-muted)]">
            Never guessed or auto-passed
          </CardContent>
        </Card>
      </div>

      {/* Filters & Commercial Clauses Sorted Critical First */}
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-base">
            <ShieldCheck className="h-4 w-4 text-[var(--axiom-accent-secondary)]" />
            Commercial Obligations &amp; Executable Eligibility Trees ({sortedFilteredConditions.length})
          </CardTitle>
          <CardDescription>
            Sorted dealbreaker/critical first. Compound AND/OR/NOT conditions preserve full disjunction alternatives.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-5">
            <Select aria-label="Filter category" value={categoryFilter} onChange={(e) => setCategoryFilter(e.target.value)}>
              <option value="all">All Categories</option>
              {categories.map((cat) => (
                <option key={cat} value={cat}>{cat}</option>
              ))}
            </Select>
            <Select aria-label="Filter criticality" value={critFilter} onChange={(e) => setCritFilter(e.target.value)}>
              <option value="all">All Criticality</option>
              <option value="dealbreaker">Dealbreaker</option>
              <option value="critical">Critical</option>
              <option value="high">High</option>
              <option value="medium">Medium</option>
              <option value="low">Low</option>
            </Select>
            <Select aria-label="Filter evaluation status" value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
              <option value="all">All Eval States</option>
              <option value="satisfied">Satisfied</option>
              <option value="unsatisfied">Unsatisfied</option>
              <option value="unknown">Unknown</option>
            </Select>
            <Select aria-label="Filter responsible party" value={partyFilter} onChange={(e) => setPartyFilter(e.target.value)}>
              <option value="all">All Parties</option>
              {parties.map((p) => (
                <option key={p} value={p}>{p}</option>
              ))}
            </Select>
            <Select
              aria-label="Filter deadline presence"
              value={deadlineFilter}
              onChange={(e) => setDeadlineFilter(e.target.value as "all" | "with_deadline" | "none")}
            >
              <option value="all">Any Deadline</option>
              <option value="with_deadline">With Explicit Deadline</option>
              <option value="none">No Deadline</option>
            </Select>
          </div>

          {sortedFilteredConditions.length === 0 ? (
            <Alert variant="info" title="No Matching Conditions">
              No commercial or eligibility clauses match your active filter criteria.
            </Alert>
          ) : (
            <div className="space-y-3">
              {sortedFilteredConditions.map((cond) => {
                const lg = (cond.logic_group_json ?? {}) as Record<string, unknown>;
                const crit = String(lg.criticality ?? "medium").toLowerCase();
                const party = String(lg.responsible_party ?? "Bidder");
                const deadline = lg.deadline ? String(lg.deadline) : null;
                const exceptions = Array.isArray(lg.exceptions) ? (lg.exceptions as string[]) : [];
                const ast = (lg.executable_ast ?? lg.logic_tree) as AstNode | undefined;
                const evalInfo = evaluationByConditionId.get(cond.id);
                const evalState = String(evalInfo?.status ?? "unknown");

                return (
                  <div
                    key={cond.id}
                    className="space-y-3 rounded-lg border border-[var(--axiom-border-subtle)] bg-[var(--axiom-bg-surface)] p-4 text-xs"
                  >
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <div>
                        <div className="flex flex-wrap items-center gap-2">
                          <Badge
                            variant={
                              crit === "dealbreaker" || crit === "critical" || crit === "high"
                                ? "critical"
                                : "warning"
                            }
                          >
                            {crit}
                          </Badge>
                          <Badge
                            variant={
                              evalState === "satisfied"
                                ? "healthy"
                                : evalState === "unsatisfied"
                                ? "critical"
                                : "warning"
                            }
                          >
                            eval: {evalState}
                          </Badge>
                          <span className="font-semibold text-[var(--axiom-text-primary)]">
                            {cond.parameter_label}
                          </span>
                        </div>
                        <p className="mt-1.5 text-[var(--axiom-text-secondary)]">
                          &ldquo;{cond.original_wording}&rdquo;
                        </p>
                      </div>
                    <div className="flex flex-wrap gap-1.5">
                      <Button size="sm" variant="outline" asChild>
                        <Link href={`/tenders/${tenderId}/evidence?req=${encodeURIComponent(cond.id)}`}>
                          <FileSearch className="h-3.5 w-3.5" />
                          View Source
                        </Link>
                      </Button>
                      <Button
                        size="sm"
                        variant="ghost"
                        onClick={() =>
                          askCopilotAbout(
                            `Explain commercial condition "${cond.parameter_label}" including logical OR alternatives and exceptions.`,
                            { selectedConditionId: cond.id, selectedRequirementId: cond.id }
                          )
                        }
                      >
                        <Sparkles className="h-3.5 w-3.5" />
                        Ask Copilot
                      </Button>
                    </div>
                    </div>

                    <div className="flex flex-wrap gap-3 text-[11px] text-[var(--axiom-text-muted)]">
                      <span>Party: {party}</span>
                      {deadline ? <span>Deadline: {deadline}</span> : null}
                      {exceptions.length > 0 ? <span>Exceptions: {exceptions.join("; ")}</span> : null}
                    </div>

                    {ast ? (
                      <div className="rounded-md border border-[var(--axiom-border-subtle)] bg-[var(--axiom-bg-elevated)]/40 p-2.5">
                        <div className="mb-1.5 text-[10px] font-semibold uppercase tracking-wider text-[var(--axiom-text-muted)]">
                          Structured Logic AST
                        </div>
                        <AstTreeViewer node={ast} />
                      </div>
                    ) : null}
                  </div>
                );
              })}
            </div>
          )}
        </CardContent>
      </Card>

      {/* Profile Form + Document Checklist */}
      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-base">
              <Building2 className="h-4 w-4 text-[var(--axiom-accent-primary)]" />
              Manufacturer Profile (Isolated Bid Evaluation)
            </CardTitle>
            <CardDescription>
              Missing fields evaluate strictly as Unknown—never assumed compliant.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <form onSubmit={handleSaveProfile} className="space-y-3">
              <div className="grid gap-3 sm:grid-cols-2">
                <div className="space-y-1">
                  <Label htmlFor="prof-company">Company Name</Label>
                  <Input id="prof-company" value={companyName} onChange={(e) => setCompanyName(e.target.value)} />
                </div>
                <div className="space-y-1">
                  <Label htmlFor="prof-turnover">Avg Annual Turnover (USD)</Label>
                  <Input id="prof-turnover" type="number" value={turnoverUsd} onChange={(e) => setTurnoverUsd(e.target.value)} />
                </div>
                <div className="space-y-1">
                  <Label htmlFor="prof-networth">Net Worth (USD)</Label>
                  <Input id="prof-networth" type="number" value={netWorthUsd} onChange={(e) => setNetWorthUsd(e.target.value)} />
                </div>
                <div className="space-y-1">
                  <Label htmlFor="prof-certs">Certifications (CSV)</Label>
                  <Input id="prof-certs" placeholder="ISO 9001, API 610" value={certificationsCsv} onChange={(e) => setCertificationsCsv(e.target.value)} />
                </div>
                <div className="space-y-1">
                  <Label htmlFor="prof-docs">Available Documents (CSV)</Label>
                  <Input id="prof-docs" placeholder="ISO Certificate, Audited Accounts" value={docsCsv} onChange={(e) => setDocsCsv(e.target.value)} />
                </div>
                <div className="space-y-1">
                  <Label htmlFor="prof-bidsec">Bid Security Ready?</Label>
                  <Select id="prof-bidsec" value={bidSecurityReady} onChange={(e) => setBidSecurityReady(e.target.value)}>
                    <option value="unknown">Unknown / Not Verified</option>
                    <option value="true">Yes, Ready</option>
                    <option value="false">No</option>
                  </Select>
                </div>
                <div className="space-y-1">
                  <Label htmlFor="prof-msme">MSME / Exemption Eligible?</Label>
                  <Select id="prof-msme" value={msmeExempt} onChange={(e) => setMsmeExempt(e.target.value)}>
                    <option value="unknown">Unknown</option>
                    <option value="true">Yes</option>
                    <option value="false">No</option>
                  </Select>
                </div>
                <div className="space-y-1">
                  <Label htmlFor="prof-proj">Reference Project Name</Label>
                  <Input id="prof-proj" value={projName} onChange={(e) => setProjName(e.target.value)} />
                </div>
                <div className="space-y-1">
                  <Label htmlFor="prof-proj-val">Reference Project Value (USD)</Label>
                  <Input id="prof-proj-val" type="number" value={projValueUsd} onChange={(e) => setProjValueUsd(e.target.value)} />
                </div>
                <div className="space-y-1">
                  <Label htmlFor="prof-proj-yr">Completion Year</Label>
                  <Input id="prof-proj-yr" type="number" value={projYear} onChange={(e) => setProjYear(e.target.value)} />
                </div>
              </div>
              <Button type="submit" size="sm" disabled={upsertProfile.isPending}>
                <Save className="h-3.5 w-3.5" />
                {upsertProfile.isPending ? "Recomputing…" : "Save Profile & Re-Evaluate"}
              </Button>
            </form>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-base">
              <CheckSquare className="h-4 w-4 text-[var(--axiom-accent-secondary)]" />
              Submission Document Checklist ({checklistItems.length})
            </CardTitle>
            <CardDescription>
              Required documents cross-checked against your profile; missing evidence stays Unknown.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-2 max-h-[420px] overflow-y-auto text-xs">
            {checklistItems.length === 0 ? (
              <p className="text-[var(--axiom-text-muted)]">No submission documents flagged yet.</p>
            ) : (
              checklistItems.map((item, idx) => {
                const st = String(item.status ?? "unknown").toLowerCase();
                return (
                  <div
                    key={idx}
                    className="flex items-center justify-between gap-2 rounded border border-[var(--axiom-border-subtle)] px-3 py-2"
                  >
                    <div>
                      <div className="font-medium">{String(item.document_name ?? item.title ?? "Document")}</div>
                      <div className="text-[11px] text-[var(--axiom-text-muted)]">
                        {String(item.notes ?? item.clause_ref ?? "")}
                      </div>
                    </div>
                    <Badge
                      variant={
                        st === "present" || st === "available" || st === "satisfied"
                          ? "healthy"
                          : st === "missing" || st === "unsatisfied"
                          ? "critical"
                          : "warning"
                      }
                    >
                      {st}
                    </Badge>
                  </div>
                );
              })
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
