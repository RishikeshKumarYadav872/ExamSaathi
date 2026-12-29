import type { Metadata } from "next";
import { Suspense } from "react";

import { Learn } from "@/components/learn/learn";

export const metadata: Metadata = { title: "Learn" };

export default function Page() {
  return (
    <Suspense>
      <Learn />
    </Suspense>
  );
}
