"use client";

import * as React from "react";
import { Alert } from "@/components/ui/feedback";
import { Button } from "@/components/ui/button";

interface ErrorBoundaryState {
  hasError: boolean;
  message: string;
}

export class ErrorBoundary extends React.Component<
  { children: React.ReactNode },
  ErrorBoundaryState
> {
  constructor(props: { children: React.ReactNode }) {
    super(props);
    this.state = { hasError: false, message: "" };
  }

  static getDerivedStateFromError(error: Error): ErrorBoundaryState {
    return {
      hasError: true,
      message: error.message || "Unexpected interface error occurred.",
    };
  }

  override render() {
    if (this.state.hasError) {
      return (
        <div className="p-6">
          <Alert variant="critical" title="Workbench Error Boundary">
            <p className="mb-3">{this.state.message}</p>
            <Button
              size="sm"
              variant="secondary"
              onClick={() => this.setState({ hasError: false, message: "" })}
            >
              Reset View
            </Button>
          </Alert>
        </div>
      );
    }
    return this.props.children;
  }
}
