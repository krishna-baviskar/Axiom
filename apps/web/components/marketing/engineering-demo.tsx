"use client";

import * as React from "react";
import { AlertTriangle, CheckCircle2, Info } from "lucide-react";
import { AnimatedNumber, MotionSectionReveal } from "@/components/marketing/motion-primitives";

// Standard gravity constant matching apps/api/axiom/engineering/hydraulic.py (_GRAVITY = Decimal("9.80665"))
const GRAVITY_M_S2 = 9.80665;

export interface HydraulicCalculationOutput {
  hydraulicPowerKw: number;
  shaftPowerKw: number;
  marginKw: number;
  isMotorAdequate: boolean;
}

export function computeHypotheticalPumpPower(params: {
  flowM3h: number;
  headM: number;
  motorKw: number;
  densityKgM3: number;
  efficiencyPct: number;
}): HydraulicCalculationOutput {
  const safeFlow = Math.max(0, params.flowM3h);
  const safeHead = Math.max(0, params.headM);
  const safeDensity = Math.max(1, params.densityKgM3);
  const safeEff = Math.min(100, Math.max(1, params.efficiencyPct)) / 100;

  const hydraulicPowerKw = (safeDensity * GRAVITY_M_S2 * safeFlow * safeHead) / 3_600_000;
  const shaftPowerKw = hydraulicPowerKw / safeEff;
  const marginKw = params.motorKw - shaftPowerKw;

  return {
    hydraulicPowerKw,
    shaftPowerKw,
    marginKw,
    isMotorAdequate: params.motorKw >= shaftPowerKw,
  };
}

export function EngineeringDemoSection() {
  const [flowM3h, setFlowM3h] = React.useState(240);
  const [headM, setHeadM] = React.useState(75);
  const [motorKw, setMotorKw] = React.useState(55);
  const [densityKgM3, setDensityKgM3] = React.useState(1000);
  const [efficiencyPct, setEfficiencyPct] = React.useState(78);

  const result = React.useMemo(
    () =>
      computeHypotheticalPumpPower({
        flowM3h,
        headM,
        motorKw,
        densityKgM3,
        efficiencyPct,
      }),
    [flowM3h, headM, motorKw, densityKgM3, efficiencyPct]
  );

  const applyPreset = (preset: { flow: number; head: number; motor: number; density: number; eff: number }) => {
    setFlowM3h(preset.flow);
    setHeadM(preset.head);
    setMotorKw(preset.motor);
    setDensityKgM3(preset.density);
    setEfficiencyPct(preset.eff);
  };

  return (
    <section
      id="engineering-demo"
      aria-labelledby="engineering-demo-heading"
      className="border-b py-16 sm:py-20"
      style={{
        backgroundColor: "var(--axiom-bg-surface)",
        borderColor: "var(--axiom-border-subtle)",
      }}
    >
      <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
        <MotionSectionReveal className="flex flex-wrap items-end justify-between gap-4">
          <div className="max-w-3xl space-y-2.5">
            <span
              className="inline-block rounded border px-2 py-0.5 text-[10px] font-bold tracking-wider uppercase"
              style={{
                backgroundColor: "var(--axiom-status-warning-tint)",
                borderColor: "var(--axiom-status-warning)",
                color: "var(--axiom-status-warning)",
              }}
            >
              Hypothetical Simulation Only · Not Tender Facts
            </span>
            <h2
              id="engineering-demo-heading"
              className="text-2xl font-bold tracking-tight sm:text-3xl"
              style={{ color: "var(--axiom-text-primary)" }}
            >
              Deterministic Hydraulic &amp; Motor Power Proof Calculator
            </h2>
            <p className="text-sm sm:text-base" style={{ color: "var(--axiom-text-secondary)" }}>
              Adjust pump operating parameters to inspect deterministic hydraulic demand, shaft power,
              and basic driver adequacy verification matching AXIOM&apos;s backend physics constants.
            </p>
          </div>

          <div className="flex flex-wrap gap-2 text-xs">
            <button
              type="button"
              onClick={() => applyPreset({ flow: 240, head: 75, motor: 55, density: 1000, eff: 78 })}
              className="rounded-md border px-3 py-1.5 font-medium"
              style={{
                backgroundColor: "var(--axiom-bg-canvas)",
                borderColor: "var(--axiom-border-subtle)",
                color: "var(--axiom-text-primary)",
              }}
            >
              Motor Overload Case
            </button>
            <button
              type="button"
              onClick={() => applyPreset({ flow: 240, head: 75, motor: 75, density: 1000, eff: 80 })}
              className="rounded-md border px-3 py-1.5 font-medium"
              style={{
                backgroundColor: "var(--axiom-bg-canvas)",
                borderColor: "var(--axiom-border-subtle)",
                color: "var(--axiom-text-primary)",
              }}
            >
              Feasible 75 kW Frame
            </button>
            <button
              type="button"
              onClick={() => applyPreset({ flow: 190, head: 88, motor: 75, density: 1180, eff: 74 })}
              className="rounded-md border px-3 py-1.5 font-medium"
              style={{
                backgroundColor: "var(--axiom-bg-canvas)",
                borderColor: "var(--axiom-border-subtle)",
                color: "var(--axiom-text-primary)",
              }}
            >
              Dense Brine (SG 1.18)
            </button>
          </div>
        </MotionSectionReveal>

        <div className="mt-8 grid gap-6 lg:grid-cols-12">
          {/* Inputs Panel */}
          <div
            className="grid gap-4 rounded-xl border p-5 sm:grid-cols-2 lg:col-span-6"
            style={{
              backgroundColor: "var(--axiom-bg-canvas)",
              borderColor: "var(--axiom-border-subtle)",
            }}
          >
            {[
              { id: "sim-flow", label: "Flow Rate Q (m3/h)", val: flowM3h, min: 10, max: 1000, step: 5, set: setFlowM3h },
              { id: "sim-head", label: "Total Dynamic Head H (m)", val: headM, min: 5, max: 300, step: 1, set: setHeadM },
              { id: "sim-motor", label: "Motor Rating (kW)", val: motorKw, min: 1, max: 500, step: 1, set: setMotorKw },
              { id: "sim-density", label: "Fluid Density rho (kg/m3)", val: densityKgM3, min: 500, max: 2000, step: 10, set: setDensityKgM3 },
              { id: "sim-eff", label: "Pump Efficiency eta (%)", val: efficiencyPct, min: 20, max: 95, step: 1, set: setEfficiencyPct },
            ].map((fld) => (
              <div key={fld.id} className="space-y-1.5">
                <label
                  htmlFor={fld.id}
                  className="block text-xs font-medium"
                  style={{ color: "var(--axiom-text-secondary)" }}
                >
                  {fld.label}
                </label>
                <input
                  id={fld.id}
                  type="number"
                  min={fld.min}
                  max={fld.max}
                  step={fld.step}
                  value={fld.val}
                  onChange={(e) => {
                    const num = Number(e.target.value);
                    if (Number.isFinite(num)) fld.set(num);
                  }}
                  className="tabular-nums-engineering h-9 w-full rounded-md border px-3 text-sm"
                  style={{
                    backgroundColor: "var(--axiom-bg-surface)",
                    borderColor: "var(--axiom-border-strong)",
                    color: "var(--axiom-text-primary)",
                  }}
                />
              </div>
            ))}

            <div className="flex items-end">
              <div
                className="w-full rounded-md border px-3 py-2 font-mono text-[11px]"
                style={{
                  backgroundColor: "var(--axiom-bg-surface)",
                  borderColor: "var(--axiom-border-subtle)",
                  color: "var(--axiom-text-muted)",
                }}
              >
                g = {GRAVITY_M_S2} m/s²
              </div>
            </div>
          </div>

          {/* Proof Verdict + Assumptions */}
          <div
            className="flex flex-col justify-between space-y-5 rounded-xl border p-5 lg:col-span-6"
            style={{
              backgroundColor: "var(--axiom-bg-canvas)",
              borderColor: result.isMotorAdequate
                ? "var(--axiom-status-healthy)"
                : "var(--axiom-status-critical)",
            }}
          >
            <div className="flex flex-wrap items-center justify-between gap-2 border-b pb-3" style={{ borderColor: "var(--axiom-border-subtle)" }}>
              <span className="text-xs font-semibold uppercase tracking-wider" style={{ color: "var(--axiom-text-muted)" }}>
                Deterministic Constraint Check (`P_motor &gt;= P_shaft`)
              </span>
              <span
                className="inline-flex items-center gap-1.5 rounded px-2.5 py-1 text-xs font-bold"
                style={{
                  backgroundColor: result.isMotorAdequate
                    ? "var(--axiom-status-healthy-tint)"
                    : "var(--axiom-status-critical-tint)",
                  color: result.isMotorAdequate
                    ? "var(--axiom-status-healthy)"
                    : "var(--axiom-status-critical)",
                }}
              >
                {result.isMotorAdequate ? (
                  <>
                    <CheckCircle2 className="h-3.5 w-3.5" />
                    <span>Satisfied</span>
                  </>
                ) : (
                  <>
                    <AlertTriangle className="h-3.5 w-3.5" />
                    <span>Contradiction: Motor Undersized</span>
                  </>
                )}
              </span>
            </div>

            <div className="grid gap-3 sm:grid-cols-3">
              <div className="rounded-lg border p-3" style={{ borderColor: "var(--axiom-border-subtle)", backgroundColor: "var(--axiom-bg-surface)" }}>
                <div className="text-[11px]" style={{ color: "var(--axiom-text-muted)" }}>
                  Hydraulic Power
                </div>
                <div className="mt-1 text-lg font-bold" style={{ color: "var(--axiom-text-primary)" }}>
                  <AnimatedNumber value={result.hydraulicPowerKw} decimals={2} suffix="kW" />
                </div>
              </div>

              <div className="rounded-lg border p-3" style={{ borderColor: "var(--axiom-border-subtle)", backgroundColor: "var(--axiom-bg-surface)" }}>
                <div className="text-[11px]" style={{ color: "var(--axiom-text-muted)" }}>
                  Shaft Demand
                </div>
                <div className="mt-1 text-lg font-bold" style={{ color: "var(--axiom-accent-secondary)" }}>
                  <AnimatedNumber value={result.shaftPowerKw} decimals={2} suffix="kW" />
                </div>
              </div>

              <div className="rounded-lg border p-3" style={{ borderColor: "var(--axiom-border-subtle)", backgroundColor: "var(--axiom-bg-surface)" }}>
                <div className="text-[11px]" style={{ color: "var(--axiom-text-muted)" }}>
                  Motor Margin
                </div>
                <div
                  className="mt-1 text-lg font-bold"
                  style={{
                    color: result.isMotorAdequate
                      ? "var(--axiom-status-healthy)"
                      : "var(--axiom-status-critical)",
                  }}
                >
                  <AnimatedNumber value={result.marginKw} decimals={2} suffix="kW" />
                </div>
              </div>
            </div>

            <div
              className="space-y-1.5 rounded-lg border p-3 text-xs"
              style={{
                backgroundColor: "var(--axiom-bg-surface)",
                borderColor: "var(--axiom-border-subtle)",
                color: "var(--axiom-text-secondary)",
              }}
            >
              <div className="flex items-center gap-1.5 font-semibold" style={{ color: "var(--axiom-text-primary)" }}>
                <Info className="h-3.5 w-3.5" style={{ color: "var(--axiom-accent-secondary)" }} />
                <span>Explicit Modeling Assumptions &amp; Limitations</span>
              </div>
              <ul className="list-disc space-y-1 pl-4 text-[11px]">
                <li>Evaluates steady-state rated operating point only: P_hyd = (rho * g * Q * H) / 3.6e6.</li>
                <li>Does not include bearing/seal mechanical drag, transmission losses, or API 610 motor sizing safety margins (e.g. 110%–125% rated power).</li>
                <li>Complete pump selection requires manufacturer HQ curves, Best Efficiency Point (BEP), runout limits, and suction NPSHa vs NPSH3 validation.</li>
              </ul>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
