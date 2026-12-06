"use client";

import * as React from "react";
import Link from "next/link";
import { FlaskConical, Play, ShieldAlert, Sparkles } from "lucide-react";
import { HydraulicOperatingCurveChart } from "@/components/charts/axiom-charts";
import { usePageContext } from "@/features/copilot/hooks/use-page-context";
import { useSelectionContext } from "@/features/copilot/hooks/use-selection-context";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Alert } from "@/components/ui/feedback";
import { Input, Label, Select } from "@/components/ui/form-primitives";
import { PanelLoadingSkeleton } from "@/components/common/loading-states";
import {
  useCounterfactualMutation,
  useEngineeringReportQuery,
  usePumpsQuery,
} from "@/hooks/use-axiom";

export function EngineeringLabView({ tenderId }: { tenderId: string }) {
  const report = useEngineeringReportQuery(tenderId);
  const pumps = usePumpsQuery(tenderId);
  const counterfactual = useCounterfactualMutation(tenderId);
  const { askCopilotAbout } = useSelectionContext();
  usePageContext({ pageType: "engineering", visibleChartIds: ["hydraulic_operating_curve"] });

  const [selectedPumpId, setSelectedPumpId] = React.useState<string>("");
  const [flowM3h, setFlowM3h] = React.useState("120");
  const [headM, setHeadM] = React.useState("65");
  const [motorKw, setMotorKw] = React.useState("45");
  const [effPct, setEffPct] = React.useState("78");
  const [densityKgM3, setDensityKgM3] = React.useState("1000");

  const handleSimulate = (e: React.FormEvent) => {
    e.preventDefault();
    counterfactual.mutate({
      pump_id: selectedPumpId || undefined,
      scenario_name: "Sales Engineer Hypothetical What-If Boundary",
      flow_m3h: flowM3h.trim() ? Number(flowM3h) : undefined,
      head_m: headM.trim() ? Number(headM) : undefined,
      motor_power_kw: motorKw.trim() ? Number(motorKw) : undefined,
      efficiency_pct: effPct.trim() ? Number(effPct) : undefined,
      density_kg_m3: densityKgM3.trim() ? Number(densityKgM3) : undefined,
    });
  };

  if (report.isLoading) return <PanelLoadingSkeleton rows={5} />;

  if (report.isError || !report.data) {
    return (
      <Alert variant="critical" title="Engineering Validation Report Unavailable">
        {report.error instanceof Error ? report.error.message : "Failed loading proofs."}
      </Alert>
    );
  }

  const r = report.data;

  return (
    <div className="space-y-6">
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Card>
          <CardHeader className="pb-2">
            <CardDescription>Definite Contradictions</CardDescription>
            <CardTitle className="tabular-nums-engineering text-2xl text-[var(--axiom-status-critical)]">
              {r.definite_contradictions_count}
            </CardTitle>
          </CardHeader>
          <CardContent className="text-xs text-[var(--axiom-text-muted)]">
            Physics or Z3 unsatisfiable constraints
          </CardContent>
        </Card>
        <Card>
          <CardHeader className="pb-2">
            <CardDescription>Engineering Concerns</CardDescription>
            <CardTitle className="tabular-nums-engineering text-2xl text-[var(--axiom-status-warning)]">
              {r.engineering_concerns_count}
            </CardTitle>
          </CardHeader>
          <CardContent className="text-xs text-[var(--axiom-text-muted)]">
            Margin, NPSH, or unit discrepancy alerts
          </CardContent>
        </Card>
        <Card>
          <CardHeader className="pb-2">
            <CardDescription>Advisories</CardDescription>
            <CardTitle className="tabular-nums-engineering text-2xl">{r.advisories_count}</CardTitle>
          </CardHeader>
          <CardContent className="text-xs text-[var(--axiom-text-muted)]">
            Explicitly labelled corrosion/OEM advisories
          </CardContent>
        </Card>
        <Card>
          <CardHeader className="pb-2">
            <CardDescription>Missing Proof Inputs</CardDescription>
            <CardTitle className="tabular-nums-engineering text-2xl">{r.indeterminate_missing_count}</CardTitle>
          </CardHeader>
          <CardContent className="text-xs text-[var(--axiom-text-muted)]">
            Never backfilled with typical assumptions
          </CardContent>
        </Card>
      </div>

      {/* Findings Cards */}
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-base">
            <ShieldAlert className="h-4 w-4 text-[var(--axiom-status-warning)]" />
            Deterministic Engineering Validation Proofs ({r.findings.length})
          </CardTitle>
          <CardDescription>
            Full equation provenance, inputs, Z3 subset-minimal conflict cores, assumptions, and limitations.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          {r.findings.length === 0 ? (
            <Alert variant="healthy" title="No Engineering Contradictions Recorded">
              {r.requires_pump_curve_and_oem_data
                ? "All stated inputs satisfy deterministic checks; OEM performance curves and BEP remain required for final pump selection."
                : "All checks passed cleanly."}
            </Alert>
          ) : (
            r.findings.map((f) => {
              const resJson = (f.results_json ?? {}) as Record<string, unknown>;
              const assumpJson = (f.assumptions_json ?? {}) as Record<string, unknown>;
              const equation = resJson.equation ? String(resJson.equation) : null;
              const resultVal = resJson.result ? String(resJson.result) : null;
              const suggested = resJson.suggested_clarification
                ? String(resJson.suggested_clarification)
                : null;
              const assumptions = Array.isArray(assumpJson.assumptions)
                ? (assumpJson.assumptions as string[])
                : [];
              const limitations = Array.isArray(assumpJson.applicability_limitations)
                ? (assumpJson.applicability_limitations as string[])
                : [];

              return (
                <div
                  key={f.id}
                  className="space-y-3 rounded-lg border border-[var(--axiom-border-subtle)] bg-[var(--axiom-bg-canvas)] p-4 text-xs"
                >
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div>
                      <div className="flex items-center gap-2">
                        <Badge
                          variant={
                            f.severity === "critical" || f.severity === "high"
                              ? "critical"
                              : "warning"
                          }
                        >
                          {f.severity} · {f.finding_type}
                        </Badge>
                        <span className="font-semibold text-[var(--axiom-text-primary)]">{f.title}</span>
                      </div>
                      <p className="mt-1 text-[var(--axiom-text-secondary)]">{f.description}</p>
                    </div>
                    <div className="flex flex-wrap gap-1.5">
                      {f.requirement_id ? (
                        <Button size="sm" variant="outline" asChild>
                          <Link href={`/tenders/${tenderId}/evidence?req=${encodeURIComponent(f.requirement_id)}`}>
                            Source Evidence
                          </Link>
                        </Button>
                      ) : null}
                      <Button
                        size="sm"
                        variant="ghost"
                        onClick={() =>
                          askCopilotAbout(
                            `Explain engineering finding "${f.title}", which inputs caused it, and its Z3 conflict core.`,
                            { selectedFindingId: f.id, selectedRequirementId: f.requirement_id ?? null }
                          )
                        }
                      >
                        <Sparkles className="h-3.5 w-3.5" />
                        Ask Copilot
                      </Button>
                    </div>
                  </div>

                  <div className="grid gap-3 md:grid-cols-3">
                    <div className="rounded border border-[var(--axiom-border-subtle)] bg-[var(--axiom-bg-surface)] p-2.5">
                      <div className="text-[10px] font-semibold uppercase text-[var(--axiom-text-muted)]">
                        Equation &amp; Result
                      </div>
                      <div className="mt-1 font-mono text-[11px]">{equation || "Constraint proof"}</div>
                      {resultVal ? <div className="mt-1 font-semibold">{resultVal}</div> : null}
                    </div>
                    <div className="rounded border border-[var(--axiom-border-subtle)] bg-[var(--axiom-bg-surface)] p-2.5">
                      <div className="text-[10px] font-semibold uppercase text-[var(--axiom-text-muted)]">
                        Inputs Used
                      </div>
                      <pre className="mt-1 overflow-x-auto font-mono text-[10px] text-[var(--axiom-text-secondary)]">
                        {JSON.stringify(f.inputs_json, null, 2)}
                      </pre>
                    </div>
                    <div className="rounded border border-[var(--axiom-border-subtle)] bg-[var(--axiom-bg-surface)] p-2.5">
                      <div className="text-[10px] font-semibold uppercase text-[var(--axiom-text-muted)]">
                        Assumptions &amp; Limitations
                      </div>
                      <ul className="mt-1 list-disc pl-4 space-y-0.5 text-[11px] text-[var(--axiom-text-secondary)]">
                        {assumptions.map((a, i) => (
                          <li key={`a-${i}`}>{a}</li>
                        ))}
                        {limitations.map((l, i) => (
                          <li key={`l-${i}`}>{l}</li>
                        ))}
                      </ul>
                    </div>
                  </div>

                  {f.minimal_unsat_core_json.length > 0 ? (
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span className="text-[10px] font-semibold uppercase text-[var(--axiom-status-critical)]">
                        Z3 Minimal Conflict Core:
                      </span>
                      {f.minimal_unsat_core_json.map((cid) => (
                        <Badge key={cid} variant="critical">
                          {cid}
                        </Badge>
                      ))}
                    </div>
                  ) : null}

                  {suggested ? (
                    <Alert variant="info" title="Suggested Pre-Bid Clarification">
                      {suggested}
                    </Alert>
                  ) : null}
                </div>
              );
            })
          )}
        </CardContent>
      </Card>

      {/* Isolated Counterfactual Simulator + Mathematical Boundary Chart */}
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-base">
            <FlaskConical className="h-4 w-4 text-[var(--axiom-accent-secondary)]" />
            Counterfactual Engineering Simulator (Hypothetical Isolation)
          </CardTitle>
          <CardDescription>
            Explore mathematical what-if boundaries via backend Z3 &amp; Pint without mutating extracted tender facts.
          </CardDescription>
        </CardHeader>
        <CardContent className="grid gap-6 lg:grid-cols-12">
          <form onSubmit={handleSimulate} className="space-y-3 lg:col-span-5">
            <div className="space-y-1">
              <Label htmlFor="cf-pump">Target Pump (Optional)</Label>
              <Select
                id="cf-pump"
                value={selectedPumpId}
                onChange={(e) => setSelectedPumpId(e.target.value)}
              >
                <option value="">Any / Custom Parameter Boundary</option>
                {(pumps.data?.items ?? []).map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.primary_tag} ({p.service_name || p.lifecycle_class})
                  </option>
                ))}
              </Select>
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div className="space-y-1">
                <Label htmlFor="cf-flow">Flow Q (m³/h)</Label>
                <Input id="cf-flow" type="number" step="0.1" value={flowM3h} onChange={(e) => setFlowM3h(e.target.value)} />
              </div>
              <div className="space-y-1">
                <Label htmlFor="cf-head">Head H (m)</Label>
                <Input id="cf-head" type="number" step="0.1" value={headM} onChange={(e) => setHeadM(e.target.value)} />
              </div>
              <div className="space-y-1">
                <Label htmlFor="cf-motor">Motor Ceiling (kW)</Label>
                <Input id="cf-motor" type="number" step="0.1" value={motorKw} onChange={(e) => setMotorKw(e.target.value)} />
              </div>
              <div className="space-y-1">
                <Label htmlFor="cf-eff">Efficiency (%)</Label>
                <Input id="cf-eff" type="number" step="0.1" min="5" max="100" value={effPct} onChange={(e) => setEffPct(e.target.value)} />
              </div>
              <div className="col-span-2 space-y-1">
                <Label htmlFor="cf-density">Fluid Density (kg/m³)</Label>
                <Input id="cf-density" type="number" step="1" value={densityKgM3} onChange={(e) => setDensityKgM3(e.target.value)} />
              </div>
            </div>
            <Button type="submit" size="sm" disabled={counterfactual.isPending}>
              <Play className="h-3.5 w-3.5" />
              {counterfactual.isPending ? "Running Z3 Solver…" : "Solve Hypothetical Scenario"}
            </Button>

            {counterfactual.data ? (
              <div className="space-y-2 rounded-md border border-[var(--axiom-border-strong)] bg-[var(--axiom-bg-canvas)] p-3 text-xs">
                <div className="flex items-center justify-between">
                  <span className="font-semibold">Backend Solver Outcome</span>
                  <Badge variant={counterfactual.data.solver_satisfiable ? "healthy" : "critical"}>
                    {counterfactual.data.solver_satisfiable ? "Satisfiable" : "Unsatisfiable"}
                  </Badge>
                </div>
                <div className="tabular-nums-engineering grid grid-cols-2 gap-2 text-[11px]">
                  <div>Hydraulic Power: {counterfactual.data.required_hydraulic_power_kw ?? "—"} kW</div>
                  <div>Shaft Power: {counterfactual.data.required_shaft_power_kw ?? "—"} kW</div>
                  <div>Max Flow @ H/P: {counterfactual.data.max_flow_at_fixed_head_and_power_m3h ?? "—"} m³/h</div>
                  <div>Max Head @ Q/P: {counterfactual.data.max_head_at_fixed_flow_and_power_m ?? "—"} m</div>
                </div>
                <p className="text-[10px] text-[var(--axiom-text-muted)]">
                  {counterfactual.data.disclaimer}
                </p>
              </div>
            ) : null}
          </form>

          <div className="lg:col-span-7">
            <HydraulicOperatingCurveChart
              flowM3h={Number(flowM3h) || 1}
              headM={Number(headM) || 1}
              efficiencyPct={Number(effPct) || 70}
              densityKgM3={Number(densityKgM3) || 1000}
              motorLimitKw={motorKw.trim() ? Number(motorKw) : null}
            />
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
