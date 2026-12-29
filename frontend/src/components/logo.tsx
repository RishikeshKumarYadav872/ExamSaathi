import { cn } from "@/lib/utils";

/** The marked word is the idea of the app: an answer is a marked place in your own notes. */
export function Logo({ className }: { className?: string }) {
  return (
    <span className={cn("font-heading text-lg font-semibold tracking-tight", className)}>
      Exam<span className="marked">Saathi</span>
    </span>
  );
}
