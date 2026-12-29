"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useCallback, useState } from "react";
import { Trash2 } from "lucide-react";

import { Page } from "@/components/app/page";
import { usePolled } from "@/components/app/use-polled";
import { useWorkspace } from "@/components/app/workspace";
import { StudyFormCard } from "@/components/learn/study-form";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button, buttonClass } from "@/components/ui/button";
import { ConfirmDelete } from "@/components/ui/confirm-delete";
import { deleteMaterial, listMaterials, type Material, messageOf } from "@/lib/api";
import { count, formatWhen } from "@/lib/format";
import { isRunning, KINDS, subjectOf } from "@/lib/study";

const STEP = 20;
const MOST = 100; // The API returns no more at once.
const hasRunning = ({ items }: { items: Material[] }) => items.some(isRunning);

export function Learn() {
  const { documents, error } = useWorkspace().documents;
  const wanted = useSearchParams().get("document") ?? "";
  const [limit, setLimit] = useState(STEP);
  const load = useCallback(() => listMaterials(limit), [limit]);
  const materials = usePolled(load, hasRunning);
  const ready = documents?.filter(({ status }) => status === "completed") ?? [];
  const { data } = materials;

  return (
    <Page title="Learn">
      {error && <Alert>{error}</Alert>}
      {documents === null && !error && <p className="text-sm text-muted-foreground">Loading…</p>}
      {documents && ready.length === 0 && (
        <div className="space-y-3 rounded-xl border border-dashed border-input p-5 text-sm text-muted-foreground">
          <p>
            Summaries, quizzes and flashcards are made from your own PDFs, so there must be at least
            one that is ready.
          </p>
          <Link href="/documents" className={buttonClass({ variant: "outline" })}>
            Go to documents
          </Link>
        </div>
      )}
      {ready.length > 0 && (
        // A new link such as "Learn with this" starts a new form.
        <StudyFormCard key={wanted} documents={ready} wanted={wanted} />
      )}
      {materials.error && <Alert>{materials.error}</Alert>}
      {data && data.total > 0 && (
        <section aria-labelledby="your-material" className="space-y-3">
          <h2 id="your-material" className="font-heading text-lg font-semibold">
            Your study material
          </h2>
          <ul className="divide-y overflow-hidden rounded-xl border bg-card">
            {data.items.map((material) => (
              <MaterialItem key={material.id} material={material} onChange={materials.reload} />
            ))}
          </ul>
          {data.items.length < data.total && limit < MOST && (
            <Button variant="outline" onClick={() => setLimit(limit + STEP)}>
              Show more ({count(data.total - data.items.length, "older one", "older ones")})
            </Button>
          )}
        </section>
      )}
    </Page>
  );
}

function MaterialItem({
  material,
  onChange,
}: {
  material: Material;
  onChange: () => Promise<void>;
}) {
  const [isDeleting, setIsDeleting] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const label = KINDS[material.kind].label;

  async function remove() {
    setBusy(true);
    setError(null);
    try {
      await deleteMaterial(material.id);
      await onChange();
    } catch (reason) {
      setError(messageOf(reason));
    }
    setBusy(false);
  }

  return (
    <li className="space-y-2 p-3 text-sm sm:px-4">
      <div className="flex items-center gap-3">
        <Link href={`/learn/${material.id}`} prefetch={false} className="group min-w-0 flex-1">
          <span className="font-medium underline-offset-4 group-hover:underline">{label}</span>
          <span className="block break-words text-muted-foreground">{subjectOf(material)}</span>
        </Link>
        {isRunning(material) ? (
          <Badge variant="outline" role="status" className="animate-pulse">
            In progress
          </Badge>
        ) : material.status === "failed" ? (
          <Badge variant="destructive">Failed</Badge>
        ) : (
          <time dateTime={material.created_at} className="shrink-0 text-muted-foreground">
            {formatWhen(material.created_at)}
          </time>
        )}
        <Button
          variant="ghost"
          size="icon"
          aria-label={`Delete ${label}: ${subjectOf(material)}`}
          title="Delete"
          disabled={busy}
          onClick={() => setIsDeleting(true)}
        >
          <Trash2 aria-hidden className="size-4" />
        </Button>
      </div>
      {error && <Alert>{error}</Alert>}
      {isDeleting && (
        <ConfirmDelete
          question="Delete this for good? Your document stays."
          busy={busy}
          onDelete={() => void remove()}
          onKeep={() => setIsDeleting(false)}
        />
      )}
    </li>
  );
}
