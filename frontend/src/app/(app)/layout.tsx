import { Shell } from "@/components/app/shell";
import { WorkspaceGate } from "@/components/app/workspace";

/** Everything inside needs a login. */
export default function AppLayout({ children }: LayoutProps<"/">) {
  return (
    <WorkspaceGate>
      <Shell>{children}</Shell>
    </WorkspaceGate>
  );
}
