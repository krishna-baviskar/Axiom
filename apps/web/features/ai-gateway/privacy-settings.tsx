"use client";

import * as React from "react";
import { Lock, ShieldAlert, ShieldCheck } from "lucide-react";
import type { AIProviderId, CloudConsentRecord, ProviderSummaryResponse } from "@axiom/contracts";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { AccessibleDialog } from "@/components/ui/dialog";
import { Alert } from "@/components/ui/feedback";

export function PrivacySettingsPanel({
  allowCloudProcessing,
  aiMode,
  providers,
  consents,
  onToggleCloudProcessing,
  onConsentChange,
}: {
  allowCloudProcessing: boolean;
  aiMode: string;
  providers: ProviderSummaryResponse[];
  consents: Record<string, CloudConsentRecord>;
  onToggleCloudProcessing: (enabled: boolean) => Promise<void> | void;
  onConsentChange: (providerId: AIProviderId, authorized: boolean) => Promise<void> | void;
}) {
  const [pendingConsentPid, setPendingConsentPid] = React.useState<AIProviderId | null>(null);
  const pendingConsent = pendingConsentPid ? consents[pendingConsentPid] : null;
  const pendingProvider = providers.find((p) => p.provider_id === pendingConsentPid) ?? null;

  return (
    <Card>
      <CardHeader>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <CardTitle className="flex items-center gap-2 text-base">
              <ShieldCheck className="h-4 w-4 text-[var(--axiom-accent-primary)]" />
              Confidentiality &amp; Cloud Authorization Boundary
            </CardTitle>
            <CardDescription>
              Confidential tenders default strictly to local_only mode. Cloud providers require explicit per-provider owner consent and receive only minimal untrusted-delimited excerpts — never raw files or credentials.
            </CardDescription>
          </div>
          <Badge variant={allowCloudProcessing ? "warning" : "healthy"}>
            {allowCloudProcessing ? "Cloud Authorized (Controlled)" : "Local Strict Default"}
          </Badge>
        </div>
      </CardHeader>
      <CardContent className="space-y-4 text-xs">
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-[var(--axiom-border-subtle)] bg-[var(--axiom-bg-elevated)] p-3">
          <div>
            <div className="font-semibold text-[var(--axiom-text-primary)]">
              Enable External Cloud Processing (AXIOM_ALLOW_CLOUD_PROCESSING)
            </div>
            <p className="mt-0.5 text-[var(--axiom-text-secondary)]">
              Active AI Mode: <span className="font-mono">{aiMode}</span>. Disabling blocks all non-local traffic immediately, including fallback chains and Ollama :cloud proxy models.
            </p>
          </div>
          <Button
            type="button"
            variant={allowCloudProcessing ? "destructive" : "default"}
            size="sm"
            onClick={() => void onToggleCloudProcessing(!allowCloudProcessing)}
          >
            {allowCloudProcessing ? "Revoke Cloud Access" : "Authorize Cloud Gateway"}
          </Button>
        </div>

        <Alert variant="info" title="Redaction & Confidentiality Notice">
          Automated redaction alone does not guarantee safety before third-party cloud transfer. Only grant cloud authorization when permitted under your client NDA, and keep confidential challenge packs in local_only mode.
        </Alert>

        <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
          {providers
            .filter((p) => p.requires_consent)
            .map((p) => {
              const consent = consents[p.provider_id];
              const authorized = Boolean(consent?.authorized ?? p.consent_authorized);
              return (
                <div
                  key={p.provider_id}
                  className="flex flex-col justify-between gap-2 rounded-lg border border-[var(--axiom-border-subtle)] bg-[var(--axiom-bg-canvas)] p-3"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold">{p.display_name}</span>
                    <Badge variant={authorized ? "warning" : "default"}>
                      {authorized ? "Consented" : "Blocked"}
                    </Badge>
                  </div>
                  <p className="text-[11px] text-[var(--axiom-text-muted)]">
                    {consent?.third_party_infrastructure_notice ?? p.privacy_notice}
                  </p>
                  <div className="flex items-center justify-between gap-2 pt-1">
                    {authorized ? (
                      <Button
                        type="button"
                        size="sm"
                        variant="secondary"
                        onClick={() => void onConsentChange(p.provider_id, false)}
                      >
                        <Lock className="h-3 w-3" />
                        Revoke Consent
                      </Button>
                    ) : (
                      <Button
                        type="button"
                        size="sm"
                        variant="secondary"
                        onClick={() => setPendingConsentPid(p.provider_id)}
                      >
                        <ShieldAlert className="h-3 w-3" />
                        Review &amp; Authorize
                      </Button>
                    )}
                  </div>
                </div>
              );
            })}
        </div>

        <AccessibleDialog
          open={Boolean(pendingConsentPid)}
          onClose={() => setPendingConsentPid(null)}
          title={`Authorize External Transmission to ${pendingProvider?.display_name ?? pendingConsentPid ?? ""}`}
          description="Confirm third-party data transfer disclosures before sending confidential tender excerpts."
        >
          {pendingConsent ? (
            <div className="space-y-3 text-xs">
              <div className="rounded-md border border-[var(--axiom-border-subtle)] bg-[var(--axiom-bg-elevated)] p-3 space-y-2">
                <div>
                  <span className="font-semibold text-[var(--axiom-text-primary)]">Provider Receiving Data: </span>
                  {pendingProvider?.display_name} ({pendingProvider?.base_url})
                </div>
                <div>
                  <span className="font-semibold text-[var(--axiom-text-primary)]">Content Scope: </span>
                  {pendingConsent.data_transmitted_summary}
                </div>
                <div>
                  <span className="font-semibold text-[var(--axiom-text-primary)]">Third-Party Infrastructure: </span>
                  {pendingConsent.third_party_infrastructure_notice}
                </div>
                <div>
                  <span className="font-semibold text-[var(--axiom-text-primary)]">Retention Policy: </span>
                  {pendingConsent.retention_policy_summary}
                </div>
                <div>
                  <span className="font-semibold text-[var(--axiom-text-primary)]">Expected Cost Basis: </span>
                  {pendingConsent.expected_cost_notice}
                </div>
              </div>
              <div className="flex justify-end gap-2">
                <Button type="button" variant="secondary" size="sm" onClick={() => setPendingConsentPid(null)}>
                  Cancel (Keep Blocked)
                </Button>
                <Button
                  type="button"
                  size="sm"
                  onClick={async () => {
                    if (pendingConsentPid) {
                      await onConsentChange(pendingConsentPid, true);
                    }
                    setPendingConsentPid(null);
                  }}
                >
                  Confirm &amp; Authorize Provider
                </Button>
              </div>
            </div>
          ) : null}
        </AccessibleDialog>
      </CardContent>
    </Card>
  );
}
