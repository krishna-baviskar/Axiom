"use client";

import * as React from "react";
import { LockKeyhole, ShieldCheck, UserPlus } from "lucide-react";
import { AxiomLogoMark } from "@/components/marketing/motion-primitives";
import { useToast } from "@/components/providers/toast-provider";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Alert } from "@/components/ui/feedback";
import { Input, Label } from "@/components/ui/form-primitives";
import { useLoginMutation, useRegisterMutation } from "@/hooks/use-axiom";

interface AuthGateProps {
  deploymentMode: string;
  authMode: string;
  allowSelfRegistration: boolean;
}

export function AuthGate({ deploymentMode, authMode, allowSelfRegistration }: AuthGateProps) {
  const { pushToast } = useToast();
  const loginMutation = useLoginMutation();
  const registerMutation = useRegisterMutation();

  const [mode, setMode] = React.useState<"login" | "register">("login");
  const [email, setEmail] = React.useState("");
  const [displayName, setDisplayName] = React.useState("");
  const [workspaceName, setWorkspaceName] = React.useState("");
  const [password, setPassword] = React.useState("");
  const [errorMsg, setErrorMsg] = React.useState<string | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMsg(null);
    try {
      if (mode === "login") {
        await loginMutation.mutateAsync({ email: email.trim(), password });
        pushToast({
          variant: "healthy",
          title: "Authenticated",
          description: "Secure HttpOnly session initialized.",
        });
      } else {
        await registerMutation.mutateAsync({
          email: email.trim(),
          display_name: displayName.trim(),
          password,
          workspace_name: workspaceName.trim() || undefined,
        });
        pushToast({
          variant: "healthy",
          title: "Account & Isolated Workspace Created",
          description: "Signed in via HttpOnly session cookie.",
        });
      }
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Authentication failed.";
      setErrorMsg(msg);
    }
  };

  const busy = loginMutation.isPending || registerMutation.isPending;

  return (
    <div className="flex min-h-screen items-center justify-center bg-[var(--axiom-bg-canvas)] px-4 py-12 text-[var(--axiom-text-primary)]">
      <Card className="w-full max-w-md border-[var(--axiom-border-strong)] shadow-[var(--axiom-shadow-lg)]">
        <CardHeader className="space-y-3">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2.5">
              <AxiomLogoMark />
              <div>
                <div className="text-sm font-bold tracking-wider">AXIOM</div>
                <div className="text-[11px] text-[var(--axiom-text-muted)]">
                  Zero-Loss Tender Intelligence
                </div>
              </div>
            </div>
            <Badge variant="info">
              {deploymentMode} / {authMode}
            </Badge>
          </div>
          <div>
            <CardTitle className="flex items-center gap-2 text-lg">
              <LockKeyhole className="h-4 w-4 text-[var(--axiom-accent-secondary)]" />
              {mode === "login" ? "Sign In to AXIOM Workspace" : "Create Engineer Account"}
            </CardTitle>
            <CardDescription className="mt-1">
              {mode === "login"
                ? "Authentication is mandatory in this deployment. Sessions use HttpOnly cookies + CSRF tokens — never localStorage."
                : "Provisions your user credentials with scrypt hashing and an isolated workspace boundary."}
            </CardDescription>
          </div>
        </CardHeader>
        <CardContent className="space-y-4">
          {errorMsg ? (
            <Alert variant="critical" title="Authentication Denied">
              {errorMsg}
            </Alert>
          ) : null}

          <form onSubmit={handleSubmit} className="space-y-3.5">
            {mode === "register" ? (
              <>
                <div className="space-y-1">
                  <Label htmlFor="auth-name">Full Name</Label>
                  <Input
                    id="auth-name"
                    required
                    value={displayName}
                    onChange={(e) => setDisplayName(e.target.value)}
                    placeholder="e.g., Elena Vance"
                  />
                </div>
                <div className="space-y-1">
                  <Label htmlFor="auth-workspace">Initial Workspace Name (Optional)</Label>
                  <Input
                    id="auth-workspace"
                    value={workspaceName}
                    onChange={(e) => setWorkspaceName(e.target.value)}
                    placeholder="e.g., Process Pumps EMEA"
                  />
                </div>
              </>
            ) : null}

            <div className="space-y-1">
              <Label htmlFor="auth-email">Work Email</Label>
              <Input
                id="auth-email"
                type="email"
                required
                autoComplete="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="engineer@company.com"
              />
            </div>

            <div className="space-y-1">
              <Label htmlFor="auth-password">Password</Label>
              <Input
                id="auth-password"
                type="password"
                required
                minLength={mode === "register" ? 10 : 1}
                autoComplete={mode === "login" ? "current-password" : "new-password"}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder={
                  mode === "register"
                    ? "Min 10 characters with letters + number/symbol"
                    : "Enter account password"
                }
              />
            </div>

            <Button type="submit" disabled={busy} className="w-full">
              {mode === "login" ? (
                <>
                  <ShieldCheck className="h-4 w-4" />
                  {busy ? "Signing In..." : "Sign In"}
                </>
              ) : (
                <>
                  <UserPlus className="h-4 w-4" />
                  {busy ? "Creating Account..." : "Register & Create Workspace"}
                </>
              )}
            </Button>
          </form>

          {allowSelfRegistration ? (
            <div className="border-t border-[var(--axiom-border-subtle)] pt-3 text-center text-xs text-[var(--axiom-text-secondary)]">
              {mode === "login" ? (
                <button
                  type="button"
                  onClick={() => {
                    setErrorMsg(null);
                    setMode("register");
                  }}
                  className="font-medium text-[var(--axiom-accent-secondary)] hover:underline"
                >
                  New to this workspace? Register an account
                </button>
              ) : (
                <button
                  type="button"
                  onClick={() => {
                    setErrorMsg(null);
                    setMode("login");
                  }}
                  className="font-medium text-[var(--axiom-accent-secondary)] hover:underline"
                >
                  Already have an account? Sign in
                </button>
              )}
            </div>
          ) : null}
        </CardContent>
      </Card>
    </div>
  );
}
