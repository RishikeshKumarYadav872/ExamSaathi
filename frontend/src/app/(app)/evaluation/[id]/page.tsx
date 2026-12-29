import type { Metadata } from "next";
import { Suspense } from "react";

import { RunPage } from "@/components/evaluation/run-page";

export const metadata: Metadata = { title: "Measurement" };

export default function Page({ params }: PageProps<"/evaluation/[id]">) {
  return (
    <Suspense>
      <RunPage params={params} />
    </Suspense>
  );
}
