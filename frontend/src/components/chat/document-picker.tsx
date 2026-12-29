import { useId, useState } from "react";
import { ChevronDown } from "lucide-react";

import { Button } from "@/components/ui/button";
import type { StudyDocument } from "@/lib/api";
import { count } from "@/lib/format";

const MAX_SELECTED = 50; // The API accepts no more.

type Props = {
  documents: StudyDocument[];
  /** null: all documents. */
  selected: string[] | null;
  onChange: (selected: string[] | null) => void;
};

/** Chooses which documents an answer may use. */
export function DocumentPicker({ documents, selected, onChange }: Props) {
  const [open, setOpen] = useState(false);
  const list = useId();
  const label =
    selected === null
      ? "All documents"
      : selected.length === 1
        ? documents.find(({ id }) => id === selected[0])?.display_name
        : count(selected.length, "document");

  function toggle(id: string) {
    const old = selected ?? [];
    onChange(old.includes(id) ? old.filter((other) => other !== id) : [...old, id]);
  }

  return (
    <div
      className="relative min-w-0"
      onKeyDown={(event) => event.key === "Escape" && setOpen(false)}
      onBlur={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget)) setOpen(false);
      }}
    >
      <Button
        variant="outline"
        size="small"
        aria-expanded={open}
        aria-controls={list}
        onClick={() => setOpen(!open)}
        className="max-w-60"
      >
        <span className="sr-only">Search in: </span>
        <span className="truncate">{label}</span>
        <ChevronDown aria-hidden className="size-3.5 shrink-0" />
      </Button>
      <div
        id={list}
        hidden={!open}
        // Focusable, so that a click on an empty place does not close it.
        tabIndex={-1}
        className="absolute bottom-full left-0 z-20 mb-2 max-h-72 w-72 max-w-[85vw] overflow-y-auto rounded-xl border bg-popover p-1.5 text-sm shadow-lg outline-none"
      >
        <Choice
          label="All documents"
          checked={selected === null}
          onChange={() => onChange(selected === null ? [] : null)}
        />
        <hr className="my-1" />
        {documents.map(({ id, display_name: name }) => {
          const checked = selected?.includes(id) ?? false;
          return (
            <Choice
              key={id}
              label={name}
              checked={checked}
              disabled={!checked && (selected?.length ?? 0) >= MAX_SELECTED}
              onChange={() => toggle(id)}
            />
          );
        })}
      </div>
    </div>
  );
}

type ChoiceProps = { label: string; checked: boolean; disabled?: boolean; onChange: () => void };

function Choice({ label, checked, disabled, onChange }: ChoiceProps) {
  return (
    <label className="flex cursor-pointer items-start gap-2 rounded-lg px-2 py-1.5 hover:bg-accent">
      <input
        type="checkbox"
        checked={checked}
        disabled={disabled}
        onChange={onChange}
        className="mt-1 accent-primary"
      />
      <span className="min-w-0 break-words">{label}</span>
    </label>
  );
}
