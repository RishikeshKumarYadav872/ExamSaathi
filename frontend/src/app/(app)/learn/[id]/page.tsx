import type { Metadata } from "next";
import { Suspense } from "react";

import { MaterialPage } from "@/components/learn/material-page";

export const metadata: Metadata = { title: "Study material" };

export default function Page({ params }: PageProps<"/learn/[id]">) {
  return (
    <Suspense>
      <MaterialPage params={params} />
    </Suspense>
  );
}
