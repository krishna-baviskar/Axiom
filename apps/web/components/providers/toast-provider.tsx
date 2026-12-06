"use client";

import * as React from "react";
import { AlertCircle, CheckCircle2, Info, TriangleAlert, X } from "lucide-react";
import { cn } from "@/lib/utils";

export type ToastVariant = "info" | "healthy" | "warning" | "critical";

export interface ToastItem {
  id: string;
  title: string;
  description?: string;
  variant: ToastVariant;
}

interface ToastContextValue {
  pushToast: (toast: Omit<ToastItem, "id">) => void;
  dismissToast: (id: string) => void;
}

const ToastContext = React.createContext<ToastContextValue>({
  pushToast: () => {},
  dismissToast: () => {},
});

const icons: Record<ToastVariant, React.ComponentType<{ className?: string }>> = {
  info: Info,
  healthy: CheckCircle2,
  warning: TriangleAlert,
  critical: AlertCircle,
};

const iconColors: Record<ToastVariant, string> = {
  info: "text-[var(--axiom-accent-secondary)]",
  healthy: "text-[var(--axiom-status-healthy)]",
  warning: "text-[var(--axiom-status-warning)]",
  critical: "text-[var(--axiom-status-critical)]",
};

export function ToastProvider({ children }: { children: React.ReactNode }) {
  const [toasts, setToasts] = React.useState<ToastItem[]>([]);

  const dismissToast = React.useCallback((id: string) => {
    setToasts((prev) => prev.filter((item) => item.id !== id));
  }, []);

  const pushToast = React.useCallback((toast: Omit<ToastItem, "id">) => {
    const id = `toast-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
    setToasts((prev) => [...prev.slice(-3), { ...toast, id }]);
    window.setTimeout(() => {
      setToasts((prev) => prev.filter((item) => item.id !== id));
    }, 5200);
  }, []);

  return (
    <ToastContext.Provider value={{ pushToast, dismissToast }}>
      {children}
      <div
        aria-live="polite"
        aria-label="Notifications"
        className="pointer-events-none fixed bottom-4 right-4 z-50 flex w-full max-w-sm flex-col gap-2 px-4 sm:px-0"
      >
        {toasts.map((item) => {
          const Icon = icons[item.variant];
          return (
            <div
              key={item.id}
              className={cn(
                "pointer-events-auto flex items-start gap-2.5 rounded-lg border border-[var(--axiom-border-strong)] bg-[var(--axiom-bg-surface)] p-3 text-sm text-[var(--axiom-text-primary)] shadow-[var(--axiom-shadow-md)]"
              )}
            >
              <Icon className={cn("mt-0.5 h-4 w-4 shrink-0", iconColors[item.variant])} />
              <div className="min-w-0 flex-1">
                <div className="text-xs font-semibold">{item.title}</div>
                {item.description ? (
                  <p className="mt-0.5 text-[11px] text-[var(--axiom-text-secondary)]">
                    {item.description}
                  </p>
                ) : null}
              </div>
              <button
                type="button"
                onClick={() => dismissToast(item.id)}
                aria-label="Dismiss notification"
                className="rounded p-1 text-[var(--axiom-text-muted)] hover:bg-[var(--axiom-bg-elevated)] hover:text-[var(--axiom-text-primary)]"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            </div>
          );
        })}
      </div>
    </ToastContext.Provider>
  );
}

export function useToast() {
  return React.useContext(ToastContext);
}
