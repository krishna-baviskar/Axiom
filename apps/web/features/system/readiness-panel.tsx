"use client";

import { RefreshCw, Server } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Alert } from "@/components/ui/feedback";
import { PanelLoadingSkeleton } from "@/components/common/loading-states";
import { useReadinessQuery, useSystemInfoQuery } from "@/hooks/use-axiom";

export function ReadinessPanel() {
  const readiness = useReadinessQuery();
  const sysInfo = useSystemInfoQuery();

  if (readiness.isLoading || sysInfo.isLoading) {
    return <PanelLoadingSkeleton rows={4} />;
  }

  if (readiness.isError || sysInfo.isError) {
    const message =
      (readiness.error instanceof Error ? readiness.error.message : null) ??
      (sysInfo.error instanceof Error ? sysInfo.error.message : null) ??
      "Unable to reach AXIOM backend API.";
    return (
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <Server className="h-4 w-4 text-red-400" />
            Runtime Readiness &amp; Capabilities
          </CardTitle>
        </CardHeader>
        <CardContent>
          <Alert variant="critical" title="Backend Connection Error">
            <p className="mb-3">{message}</p>
            <Button
              size="sm"
              variant="secondary"
              onClick={() => {
                void readiness.refetch();
                void sysInfo.refetch();
              }}
            >
              <RefreshCw className="h-3.5 w-3.5" />
              Retry Health Probe
            </Button>
          </Alert>
        </CardContent>
      </Card>
    );
  }

  const readyData = readiness.data;
  const infoData = sysInfo.data;

  return (
    <Card>
      <CardHeader className="flex flex-row items-start justify-between gap-4">
        <div>
          <CardTitle className="flex items-center gap-2">
            <Server className="h-4 w-4 text-blue-400" />
            Runtime Readiness &amp; HyperCore Profile
          </CardTitle>
          <CardDescription>
            Live database migration state, storage confinement, and provider diagnostics.
          </CardDescription>
        </div>
        <Button
          size="sm"
          variant="outline"
          onClick={() => {
            void readiness.refetch();
            void sysInfo.refetch();
          }}
        >
          <RefreshCw className="h-3.5 w-3.5" />
          Refresh
        </Button>
      </CardHeader>
      <CardContent className="space-y-4">
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <div className="rounded-md border border-[#263244] bg-[#0b0f14] p-3">
            <div className="text-[11px] uppercase tracking-wide text-[#6b7e95]">Deployment</div>
            <div className="mt-1 text-sm font-semibold">{infoData?.deployment_mode}</div>
          </div>
          <div className="rounded-md border border-[#263244] bg-[#0b0f14] p-3">
            <div className="text-[11px] uppercase tracking-wide text-[#6b7e95]">AI Provider</div>
            <div className="mt-1 text-sm font-semibold">{infoData?.ai_provider}</div>
          </div>
          <div className="rounded-md border border-[#263244] bg-[#0b0f14] p-3">
            <div className="text-[11px] uppercase tracking-wide text-[#6b7e95]">Workers / Profile</div>
            <div className="tabular-nums-engineering mt-1 text-sm font-semibold">
              {infoData?.worker_concurrency} workers · {infoData?.default_profile}
            </div>
          </div>
          <div className="rounded-md border border-[#263244] bg-[#0b0f14] p-3">
            <div className="text-[11px] uppercase tracking-wide text-[#6b7e95]">Upload Limit</div>
            <div className="tabular-nums-engineering mt-1 text-sm font-semibold">
              {infoData?.max_upload_mb} MB / {infoData?.max_files_per_pack} files
            </div>
          </div>
        </div>

        <div className="space-y-2">
          {readyData?.checks.map((check) => (
            <div
              key={check.name}
              className="flex items-center justify-between rounded-md border border-[#263244] bg-[#0b0f14] px-3 py-2 text-xs"
            >
              <div>
                <span className="font-semibold capitalize text-[#f3f6fa]">{check.name}: </span>
                <span className="text-[#9fb0c4]">{check.detail}</span>
              </div>
              <Badge variant={check.healthy ? "healthy" : "critical"}>
                {check.healthy ? "Healthy" : "Failed"}
              </Badge>
            </div>
          ))}
        </div>

        {(infoData?.degraded_modes?.length ?? 0) > 0 ? (
          <Alert variant="warning" title="Explicit Degraded Modes">
            <ul className="list-disc pl-4">
              {infoData?.degraded_modes?.map((mode) => (
                <li key={mode}>{mode}</li>
              ))}
            </ul>
          </Alert>
        ) : null}
      </CardContent>
    </Card>
  );
}
