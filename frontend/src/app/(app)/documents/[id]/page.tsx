import type { Metadata } from "next";
import { Suspense } from "react";

import { DocumentPage } from "@/components/documents/document-page";

export const metadata: Metadata = { title: "Document" };

export default function Page({ params }: PageProps<"/documents/[id]">) {
  return (
    <Suspense>
      <DocumentPage params={params} />
    </Suspense>
  );
}
