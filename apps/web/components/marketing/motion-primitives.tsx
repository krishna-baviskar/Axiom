"use client";

import * as React from "react";
import { motion, useInView, useReducedMotion } from "motion/react";

export const AXIOM_EASE = [0.22, 1, 0.36, 1] as const;

export function MotionSectionReveal({
  children,
  className = "",
  delay = 0,
}: {
  children: React.ReactNode;
  className?: string;
  delay?: number;
}) {
  const prefersReduced = useReducedMotion();
  const ref = React.useRef<HTMLDivElement>(null);
  const inView = useInView(ref, { once: true, amount: 0.12 });

  if (prefersReduced) {
    return <div className={className}>{children}</div>;
  }

  return (
    <motion.div
      ref={ref}
      initial={{ opacity: 0, y: 14 }}
      animate={inView ? { opacity: 1, y: 0 } : { opacity: 0, y: 14 }}
      transition={{ duration: 0.42, delay, ease: AXIOM_EASE }}
      className={className}
    >
      {children}
    </motion.div>
  );
}

export function AnimatedNumber({
  value,
  decimals = 2,
  suffix = "",
}: {
  value: number;
  decimals?: number;
  suffix?: string;
}) {
  const prefersReduced = useReducedMotion();
  const [display, setDisplay] = React.useState(value);
  const prevRef = React.useRef(value);

  React.useEffect(() => {
    if (prefersReduced) {
      setDisplay(value);
      prevRef.current = value;
      return;
    }
    const startVal = prevRef.current;
    const delta = value - startVal;
    if (Math.abs(delta) < 1e-6) {
      setDisplay(value);
      return;
    }
    const duration = 260;
    const t0 = performance.now();
    let raf = 0;

    const step = (now: number) => {
      const progress = Math.min(1, (now - t0) / duration);
      const eased = 1 - Math.pow(1 - progress, 3);
      setDisplay(startVal + delta * eased);
      if (progress < 1) {
        raf = requestAnimationFrame(step);
      } else {
        prevRef.current = value;
      }
    };
    raf = requestAnimationFrame(step);
    return () => cancelAnimationFrame(raf);
  }, [value, prefersReduced]);

  return (
    <span className="tabular-nums-engineering">
      {Number.isFinite(display) ? display.toFixed(decimals) : "—"}
      {suffix ? ` ${suffix}` : ""}
    </span>
  );
}

export function AxiomLogoMark({ className = "h-7 w-7" }: { className?: string }) {
  return (
    <svg
      viewBox="0 0 32 32"
      fill="none"
      aria-hidden="true"
      className={className}
    >
      <rect
        x="2"
        y="2"
        width="28"
        height="28"
        rx="6"
        fill="var(--axiom-bg-elevated)"
        stroke="var(--axiom-border-strong)"
        strokeWidth="1.5"
      />
      <path
        d="M8.5 22.5L16 8.5L23.5 22.5"
        stroke="var(--axiom-accent-primary)"
        strokeWidth="2.2"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      <path
        d="M11.5 18H20.5"
        stroke="var(--axiom-accent-secondary)"
        strokeWidth="2"
        strokeLinecap="round"
      />
      <circle cx="16" cy="8.5" r="2" fill="var(--axiom-accent-secondary)" />
      <circle cx="8.5" cy="22.5" r="1.75" fill="var(--axiom-text-primary)" />
      <circle cx="23.5" cy="22.5" r="1.75" fill="var(--axiom-text-primary)" />
    </svg>
  );
}
