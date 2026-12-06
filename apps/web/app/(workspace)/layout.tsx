import { WorkspaceShell } from "@/components/layout/workspace-shell";

export default function WorkspaceGroupLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return <WorkspaceShell>{children}</WorkspaceShell>;
}
