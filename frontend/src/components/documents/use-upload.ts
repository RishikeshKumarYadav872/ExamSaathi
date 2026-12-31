import { useRef, useState } from "react";

import { useWorkspace } from "@/components/app/workspace";
import { messageOf, uploadDocument } from "@/lib/api";

export function useUpload() {
  const { reload } = useWorkspace().documents;
  const [progress, setProgress] = useState<string | null>(null);
  const [problems, setProblems] = useState<string[]>([]);
  // Files can be dropped while others are still uploading. They wait here for their turn.
  const waiting = useRef<File[]>([]);
  const isRunning = useRef(false);

  async function start(files: File[]) {
    waiting.current.push(...files);
    if (isRunning.current || waiting.current.length === 0) return;
    isRunning.current = true;
    setProblems([]);
    // One after another: a bad file does not stop the others.
    for (let number = 1; waiting.current.length > 0; number++) {
      const total = number - 1 + waiting.current.length;
      setProgress(total > 1 ? `Uploading ${number} of ${total}…` : "Uploading…");
      const file = waiting.current.shift()!;
      try {
        await uploadDocument(file);
      } catch (reason) {
        setProblems((list) => [...list, `${file.name}: ${messageOf(reason)}`]);
      }
      await reload();
    }
    isRunning.current = false;
    setProgress(null);
  }

  return { progress, problems, start };
}
