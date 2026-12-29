import { type FormEvent, useState } from "react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/field";

type Props = {
  label: string;
  name: string;
  maxLength: number;
  busy: boolean;
  onSave: (name: string) => void;
  onCancel: () => void;
};

export function RenameForm({ label, name, maxLength, busy, onSave, onCancel }: Props) {
  const [value, setValue] = useState(name);
  const trimmed = value.trim();

  function save(event: FormEvent) {
    event.preventDefault();
    if (trimmed === name) onCancel();
    else if (trimmed) onSave(trimmed);
  }

  return (
    <form onSubmit={save} className="flex flex-wrap items-center gap-2">
      <Input
        aria-label={label}
        autoFocus
        maxLength={maxLength}
        value={value}
        onChange={(event) => setValue(event.target.value)}
        onKeyDown={(event) => event.key === "Escape" && onCancel()}
        className="flex-1 basis-40 py-1.5"
      />
      <Button type="submit" size="small" disabled={busy || !trimmed}>
        Save
      </Button>
      <Button variant="outline" size="small" disabled={busy} onClick={onCancel}>
        Cancel
      </Button>
    </form>
  );
}
