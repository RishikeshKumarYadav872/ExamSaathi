"use client";

import { type ReactNode, useRef } from "react";
import { Upload } from "lucide-react";

import type { useUpload } from "@/components/documents/use-upload";
import { Button, type ButtonLook } from "@/components/ui/button";

type Props = ButtonLook & { upload: ReturnType<typeof useUpload>; children?: ReactNode };

export function UploadButton({ upload, children = "Upload PDFs", ...look }: Props) {
  const input = useRef<HTMLInputElement>(null);
  return (
    <>
      <Button {...look} disabled={upload.progress !== null} onClick={() => input.current?.click()}>
        <Upload aria-hidden className="size-4" />
        {upload.progress ?? children}
      </Button>
      <input
        ref={input}
        type="file"
        accept="application/pdf,.pdf"
        multiple
        hidden
        aria-label="PDF files"
        onChange={(event) => {
          const files = Array.from(event.target.files ?? []);
          event.target.value = ""; // So the same file can be chosen again after an error.
          void upload.start(files);
        }}
      />
    </>
  );
}
