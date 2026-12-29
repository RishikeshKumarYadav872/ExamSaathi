"use client";

import { useRouter } from "next/navigation";
import { type FormEvent, type ReactNode, useEffect, useState } from "react";

import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Field, SelectField } from "@/components/ui/field";
import {
  type Chapter,
  createMaterial,
  listChapters,
  type MaterialKind,
  messageOf,
  type StudyDocument,
} from "@/lib/api";
import { KINDS, MAX_COMPARED, pagesOf, type StudyForm, toRequest } from "@/lib/study";
import { cn } from "@/lib/utils";

const KIND_NAMES = Object.keys(KINDS) as MaterialKind[];

/** `wanted` is the document that the student came from, or empty. */
export function StudyFormCard({
  documents,
  wanted,
}: {
  documents: StudyDocument[];
  wanted: string;
}) {
  const router = useRouter();
  const [form, setForm] = useState<StudyForm>({
    kind: "overview",
    documentId: documents.some(({ id }) => id === wanted) ? wanted : documents[0].id,
    part: "all",
    firstPage: "",
    lastPage: "",
    count: null,
    comparedIds: [],
    topic: "",
  });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const isComparison = form.kind === "comparison";
  const { counts } = KINDS[form.kind];
  // A document can be deleted after it was chosen.
  const document = documents.find(({ id }) => id === form.documentId) ?? documents[0];
  const comparedIds = form.comparedIds.filter((id) => documents.some((one) => one.id === id));
  const chapters = useChapters(document.id);

  function change(changes: Partial<StudyForm>) {
    setForm((old) => ({ ...old, ...changes }));
    setError(null);
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    const request = toRequest({ ...form, documentId: document.id, comparedIds }, chapters);
    if (typeof request === "string") return setError(request);
    setBusy(true);
    setError(null);
    try {
      router.push(`/learn/${(await createMaterial(request)).id}`);
    } catch (reason) {
      setError(messageOf(reason));
    }
    setBusy(false);
  }

  return (
    // noValidate: our own messages say more than those of the browser.
    <form noValidate onSubmit={submit} className="space-y-5 rounded-xl border bg-card p-4 sm:p-5">
      <fieldset>
        <legend className="mb-2 text-sm font-medium">What do you want to make?</legend>
        <div className="grid gap-2 sm:grid-cols-2">
          {KIND_NAMES.map((kind) => (
            <label
              key={kind}
              className={cn(
                "flex cursor-pointer items-start gap-2.5 rounded-lg border p-3 text-sm transition-colors has-focus-visible:ring-3 has-focus-visible:ring-ring/50",
                form.kind === kind ? "border-primary bg-accent" : "hover:bg-accent",
              )}
            >
              <input
                type="radio"
                name="kind"
                value={kind}
                checked={form.kind === kind}
                onChange={() => change({ kind })}
                className="mt-1 accent-primary outline-none"
              />
              <span>
                <span className="font-medium">{KINDS[kind].label}</span>
                <span className="block text-muted-foreground">{KINDS[kind].about}</span>
              </span>
            </label>
          ))}
        </div>
      </fieldset>

      {isComparison ? (
        <>
          <fieldset className="text-sm">
            <legend className="mb-1.5 font-medium">Documents to compare</legend>
            <div className="max-h-52 overflow-y-auto rounded-lg border border-input p-1.5">
              {documents.map(({ id, display_name: name }) => {
                const checked = comparedIds.includes(id);
                return (
                  <Choice
                    key={id}
                    checked={checked}
                    disabled={!checked && comparedIds.length >= MAX_COMPARED}
                    onChange={() =>
                      change({
                        comparedIds: checked
                          ? comparedIds.filter((other) => other !== id)
                          : [...comparedIds, id],
                      })
                    }
                  >
                    {name}
                  </Choice>
                );
              })}
            </div>
            {documents.length < 2 && (
              <p className="mt-1.5 text-muted-foreground">
                You need at least two documents that are ready.
              </p>
            )}
          </fieldset>
          <Field
            label="Topic"
            hint="Only this topic is compared, not the documents as a whole."
            placeholder="For example: normalization"
            maxLength={1000}
            value={form.topic}
            onChange={(event) => change({ topic: event.target.value })}
          />
        </>
      ) : (
        <div className="grid gap-4 sm:grid-cols-2">
          <SelectField
            label="Document"
            value={document.id}
            onChange={(event) => change({ documentId: event.target.value, part: "all" })}
          >
            {documents.map(({ id, display_name: name }) => (
              <option key={id} value={id}>
                {name}
              </option>
            ))}
          </SelectField>
          <SelectField
            label="Part"
            value={form.part}
            onChange={(event) => change({ part: event.target.value })}
          >
            <option value="all">Whole document ({document.page_count} pages)</option>
            <option value="pages">Choose pages…</option>
            {chapters.length > 0 && (
              <optgroup label="Chapters">
                {chapters.map(({ title, first_page: first, last_page: last }, index) => (
                  <option key={index} value={index}>
                    {title} ({pagesOf(first, last)?.toLowerCase()})
                  </option>
                ))}
              </optgroup>
            )}
          </SelectField>
          {form.part === "pages" && (
            <div className="grid grid-cols-2 gap-4">
              <Field
                label="From page"
                type="number"
                min={1}
                max={document.page_count}
                value={form.firstPage}
                onChange={(event) => change({ firstPage: event.target.value })}
              />
              <Field
                label="To page"
                type="number"
                min={1}
                max={document.page_count}
                value={form.lastPage}
                onChange={(event) => change({ lastPage: event.target.value })}
              />
            </div>
          )}
          {counts && (
            <SelectField
              label="How many"
              hint="At most. Those that your document does not clearly support are left out."
              value={form.count !== null && counts.includes(form.count) ? form.count : counts[0]}
              onChange={(event) => change({ count: Number(event.target.value) })}
            >
              {counts
                .toSorted((a, b) => a - b)
                .map((number) => (
                  <option key={number} value={number}>
                    {number}
                  </option>
                ))}
            </SelectField>
          )}
        </div>
      )}

      {error && <Alert>{error}</Alert>}
      <Button type="submit" disabled={busy}>
        {busy ? "Starting…" : `Make ${KINDS[form.kind].label.toLowerCase()}`}
      </Button>
    </form>
  );
}

/** Without them, the student can still choose pages. So an error here is not shown. */
function useChapters(documentId: string): Chapter[] {
  const [loaded, setLoaded] = useState<{ documentId: string; chapters: Chapter[] } | null>(null);
  useEffect(() => {
    let isOld = false;
    listChapters(documentId).then(
      (chapters) => !isOld && setLoaded({ documentId, chapters }),
      () => {},
    );
    return () => {
      isOld = true;
    };
  }, [documentId]);
  return loaded?.documentId === documentId ? loaded.chapters : [];
}

function Choice({
  children,
  ...props
}: {
  children: ReactNode;
  checked: boolean;
  disabled: boolean;
  onChange: () => void;
}) {
  return (
    <label className="flex cursor-pointer items-start gap-2 rounded-lg px-2 py-1.5 hover:bg-accent">
      <input type="checkbox" className="mt-1 accent-primary" {...props} />
      <span className="min-w-0 break-words">{children}</span>
    </label>
  );
}
