import {
  ChartColumn,
  FileText,
  GraduationCap,
  History,
  LayoutDashboard,
  Settings,
} from "lucide-react";

export const NAV = [
  { href: "/dashboard", label: "Dashboard", icon: LayoutDashboard },
  { href: "/documents", label: "Documents", icon: FileText },
  { href: "/learn", label: "Learn", icon: GraduationCap },
  { href: "/history", label: "Chat history", icon: History },
  { href: "/settings", label: "Settings", icon: Settings },
] as const;

/** Only for admins, and not in the bar of a phone, which has no room. Settings has a link too. */
export const ADMIN_NAV = { href: "/evaluation", label: "Evaluation", icon: ChartColumn } as const;
