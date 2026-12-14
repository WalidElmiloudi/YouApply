import clsx from "clsx";
import { Bell, Briefcase, Building2, LayoutDashboard, LogOut, Menu, Search, Send, Settings, UserRound, X } from "lucide-react";
import { useState } from "react";
import { NavLink, Outlet, useNavigate } from "react-router-dom";
import { useApiQuery } from "../hooks/useApi";
import { auth } from "../services/api";
import type { User } from "../types";

const NAV = [
  { to: "/", label: "Dashboard", icon: LayoutDashboard, end: true },
  { to: "/jobs", label: "Jobs", icon: Briefcase },
  { to: "/applications", label: "Applications", icon: Send },
  { to: "/contacts", label: "Companies & contacts", icon: Building2 },
  { to: "/profile", label: "Profile & CV", icon: UserRound },
  { to: "/notifications", label: "Notifications", icon: Bell },
  { to: "/settings", label: "Settings", icon: Settings },
];

export default function Layout() {
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const { data: me } = useApiQuery<User>(["me"], "/auth/me");
  const { data: unread } = useApiQuery<{ count: number }>(["notifications", "unread"], "/notifications/unread-count", { refetchInterval: 60_000 });
  const { data: config } = useApiQuery<{ demo_mode: boolean }>(["config"], "/config");

  const logout = () => { auth.clear(); navigate("/login"); };

  const sidebar = (
    <nav className="flex h-full flex-col gap-1 p-3">
      <div className="mb-4 flex items-center gap-2 px-2 py-1.5">
        <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-brand-600 text-white"><Search className="h-4 w-4" /></span>
        <span className="font-semibold text-slate-900">AI Job Hunter</span>
      </div>
      {NAV.map(({ to, label, icon: Icon, end }) => (
        <NavLink key={to} to={to} end={end} onClick={() => setOpen(false)}
          className={({ isActive }) => clsx("flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium transition",
            isActive ? "bg-brand-50 text-brand-700" : "text-slate-600 hover:bg-slate-100 hover:text-slate-900")}>
          <Icon className="h-4 w-4" />
          <span className="flex-1">{label}</span>
          {to === "/notifications" && !!unread?.count && <span className="rounded-full bg-brand-600 px-1.5 text-xs text-white">{unread.count}</span>}
        </NavLink>
      ))}
      <div className="mt-auto border-t border-slate-200 pt-3">
        <div className="truncate px-3 text-xs text-slate-500" title={me?.email}>{me?.email}</div>
        <button onClick={logout} className="mt-1 flex w-full items-center gap-3 rounded-lg px-3 py-2 text-sm text-slate-600 hover:bg-slate-100"><LogOut className="h-4 w-4" />Sign out</button>
      </div>
    </nav>
  );

  return (
    <div className="flex min-h-full">
      <aside className="sticky top-0 hidden h-screen w-60 shrink-0 border-r border-slate-200 bg-white lg:block">{sidebar}</aside>
      {open && (
        <div className="fixed inset-0 z-40 lg:hidden" onClick={() => setOpen(false)}>
          <div className="absolute inset-0 bg-slate-900/30" />
          <aside className="absolute inset-y-0 left-0 w-64 bg-white shadow-xl" onClick={(e) => e.stopPropagation()}>{sidebar}</aside>
        </div>
      )}
      <div className="flex min-w-0 flex-1 flex-col">
        {config?.demo_mode && (
          <div className="bg-amber-100 px-4 py-1.5 text-center text-xs text-amber-900">
            Demo mode: jobs come from sample data and e-mails go to a local outbox. Nothing is actually sent.
          </div>
        )}
        <header className="flex items-center gap-3 border-b border-slate-200 bg-white px-4 py-3 lg:hidden">
          <button onClick={() => setOpen(true)} aria-label="Open menu">{open ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}</button>
          <span className="font-semibold">AI Job Hunter</span>
        </header>
        <main className="mx-auto w-full max-w-7xl flex-1 px-4 py-6 sm:px-6 lg:px-8"><Outlet /></main>
      </div>
    </div>
  );
}
