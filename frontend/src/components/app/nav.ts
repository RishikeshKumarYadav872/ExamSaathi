import { FileText, History, LayoutDashboard, Settings } from "lucide-react";

export const NAV = [
  { href: "/dashboard", label: "Dashboard", icon: LayoutDashboard },
  { href: "/documents", label: "Documents", icon: FileText },
  { href: "/history", label: "Chat history", icon: History },
  { href: "/settings", label: "Settings", icon: Settings },
] as const;
