"use client";

import Link from "next/link";
import { usePathname, useSearchParams } from "next/navigation";
import { type ReactNode, Suspense, useState } from "react";
import { LogOut, MessageSquarePlus } from "lucide-react";

import { ADMIN_NAV, NAV } from "@/components/app/nav";
import { useWorkspace } from "@/components/app/workspace";
import { Logo } from "@/components/logo";
import { Alert } from "@/components/ui/alert";
import { Button, buttonClass } from "@/components/ui/button";
import { messageOf } from "@/lib/api";
import { cn } from "@/lib/utils";

const RECENT = 12;

export function Shell({ children }: { children: ReactNode }) {
  return (
    <div className="flex h-dvh flex-col md:flex-row">
      <a
        href="#content"
        className="sr-only focus:not-sr-only focus:absolute focus:z-50 focus:rounded-lg focus:bg-card focus:p-3"
      >
        Skip to the page
      </a>
      <Sidebar />
      <main id="content" className="flex min-h-0 min-w-0 flex-1 flex-col">
        {children}
      </main>
      <BottomBar />
    </div>
  );
}

function Sidebar() {
  const { profile, startNewChat, leave } = useWorkspace();
  const [error, setError] = useState<string | null>(null);

  return (
    <aside className="hidden w-60 shrink-0 flex-col gap-4 border-r border-sidebar-border bg-sidebar p-3 text-sidebar-foreground md:flex">
      <Link href="/dashboard" className="px-2 pt-1">
        <Logo />
      </Link>
      <Link href="/chat" onClick={startNewChat} className={buttonClass()}>
        <MessageSquarePlus aria-hidden className="size-4" />
        New chat
      </Link>
      <nav aria-label="Main" className="space-y-0.5">
        {NAV.map((item) => (
          <NavLink key={item.href} {...item} />
        ))}
        {profile.role === "admin" && <NavLink {...ADMIN_NAV} />}
      </nav>
      <div className="relative min-h-0 flex-1 overflow-y-auto">
        <Suspense>
          <RecentChats />
        </Suspense>
      </div>
      {error && <Alert>{error}</Alert>}
      <div className="flex items-center gap-2 border-t border-sidebar-border pt-3">
        <span className="min-w-0 flex-1 truncate px-2 text-sm font-medium" title={profile.email}>
          {profile.full_name}
        </span>
        <Button
          variant="ghost"
          size="icon"
          aria-label="Log out"
          title="Log out"
          onClick={() => leave().catch((reason) => setError(messageOf(reason)))}
        >
          <LogOut aria-hidden className="size-4" />
        </Button>
      </div>
    </aside>
  );
}

function NavLink({ href, label, icon: Icon }: (typeof NAV)[number] | typeof ADMIN_NAV) {
  const path = usePathname();
  const isHere = path === href || path.startsWith(`${href}/`);
  return (
    <Link
      href={href}
      aria-current={isHere ? "page" : undefined}
      className={cn(
        "flex items-center gap-2.5 rounded-lg px-2.5 py-2 text-sm transition-colors hover:bg-sidebar-accent",
        isHere && "bg-sidebar-accent font-medium",
      )}
    >
      <Icon aria-hidden className="size-4" />
      {label}
    </Link>
  );
}

function RecentChats() {
  const { chats } = useWorkspace().chats;
  const path = usePathname();
  const id = useSearchParams().get("id");
  if (!chats?.items.length) return null;
  return (
    <nav aria-label="Recent chats">
      <h2 className="px-2.5 pb-1 text-xs text-muted-foreground">Recent chats</h2>
      <ul className="space-y-0.5">
        {chats.items.slice(0, RECENT).map((chat) => {
          const isHere = path === "/chat" && chat.id === id;
          return (
            <li key={chat.id}>
              <Link
                href={`/chat?id=${chat.id}`}
                // Otherwise each of them would load something before anybody clicks.
                prefetch={false}
                aria-current={isHere ? "page" : undefined}
                title={chat.title}
                className={cn(
                  "block truncate rounded-lg px-2.5 py-1.5 text-sm hover:bg-sidebar-accent",
                  isHere && "bg-sidebar-accent font-medium",
                )}
              >
                {chat.title}
              </Link>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}

/** On a phone, everything is one tap away at the bottom. Logging out is on the settings page. */
function BottomBar() {
  const { startNewChat } = useWorkspace();
  const path = usePathname();
  const items = [...NAV];
  const chat = { href: "/chat", label: "New chat", icon: MessageSquarePlus } as const;
  return (
    <nav
      aria-label="Main"
      className="flex shrink-0 justify-around border-t border-sidebar-border bg-sidebar pb-[env(safe-area-inset-bottom)] md:hidden"
    >
      {[...items.slice(0, 2), chat, ...items.slice(2)].map(({ href, label, icon: Icon }) => (
        <Link
          key={href}
          href={href}
          onClick={href === "/chat" ? startNewChat : undefined}
          aria-current={path.startsWith(href) ? "page" : undefined}
          className={cn(
            "flex min-w-0 flex-1 flex-col items-center gap-1 py-2 text-[0.6875rem] text-muted-foreground",
            path.startsWith(href) && "font-medium text-foreground",
          )}
        >
          <Icon aria-hidden className="size-5" />
          <span className="max-w-full truncate">
            {label === "Chat history" ? "History" : label}
          </span>
        </Link>
      ))}
    </nav>
  );
}
