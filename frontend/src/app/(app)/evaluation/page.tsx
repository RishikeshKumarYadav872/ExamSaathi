import type { Metadata } from "next";

import { Evaluation } from "@/components/evaluation/evaluation";

export const metadata: Metadata = { title: "Evaluation" };

export default function Page() {
  return <Evaluation />;
}
