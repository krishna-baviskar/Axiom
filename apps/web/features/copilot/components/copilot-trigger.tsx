"use client";

import { Sparkles } from "lucide-react";
import { Button } from "@/components/ui/button";

export function CopilotTrigger({
  isOpen,
  onClick,
}: {
  isOpen: boolean;
  onClick: () => void;
}) {
  return (
    <Button
      type="button"
      variant={isOpen ? "secondary" : "default"}
      size="sm"
      onClick={onClick}
      aria-label={isOpen ? "Close AXIOM Copilot" : "Open AXIOM Copilot"}
      data-testid="copilot-trigger"
      className="gap-1.5 text-xs"
    >
      <Sparkles className="h-3.5 w-3.5" />
      <span className="hidden sm:inline">Copilot</span>
    </Button>
  );
}
