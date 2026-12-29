import { useState } from "react";

import { useWorkspace } from "@/components/app/workspace";
import { messageOf, uploadDocument } from "@/lib/api";

export function useUpload() {
  const { reload } = useWorkspace().documents;
  const [progress, setProgress] = useState<string | null>(null);
  const [problems, setProblems] = useState<string[]>([]);

  async function start(files: File[]) {
    if (files.length === 0 || progress !== null) return;
    setProblems([]);
    // One after another: a bad file does not stop the others.
    for (const [index, file] of files.entries()) {
      setProgress(files.length > 1 ? `Uploading ${index + 1} of ${files.length}…` : "Uploading…");
      try {
        await uploadDocument(file);
      } catch (reason) {
        setProblems((list) => [...list, `${file.name}: ${messageOf(reason)}`]);
      }
      await reload();
    }
    setProgress(null);
  }

  return { progress, problems, start };
}
