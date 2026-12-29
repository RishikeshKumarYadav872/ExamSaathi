import type { Metadata } from "next";

import { ChatHistory } from "@/components/chat-history";

export const metadata: Metadata = { title: "Chat history" };

export default function Page() {
  return <ChatHistory />;
}
