import clsx from "clsx";
import { Activity, BarChart3, Bot, BookOpenText, ClipboardCheck, GitBranch, LayoutDashboard, LogOut, Menu, Moon, ScrollText,
  Settings, Sun, Users, X, type LucideIcon } from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";
import { NavLink, useLocation } from "react-router-dom";
import { useAuth } from "../lib/auth";
import { initials } from "../lib/format";
import { useApi } from "../lib/hooks";
import { useTheme } from "../lib/theme";
import { Badge } from "./ui";

interface NavItem { to: string; label: string; icon: LucideIcon; permission?: string; badge?: number }

function Logo() {
  return (
    <div className="flex items-center gap-2.5">
      <div className="grid size-8 place-items-center rounded-lg bg-accent text-white dark:text-slate-950">
        <svg viewBox="0 0 32 32" className="size-5" aria-hidden><path d="M9 22V10h7a4 4 0 0 1 0 8h-7m7 0 5 4" fill="none" stroke="currentColor" strokeWidth="2.8" strokeLinecap="round" strokeLinejoin="round" /></svg>
      </div>
      <span className="text-[15px] font-semibold tracking-tight">RelayOps</span>
    </div>
  );
}

function Sidebar({ items, onNavigate }: { items: NavItem[][]; onNavigate?: () => void }) {
  const { session } = useAuth();
  return (
    <div className="flex h-full flex-col">
      <div className="flex h-16 items-center px-5"><Logo /></div>
      <div className="mx-3 mb-4 rounded-lg border border-line bg-subtle/60 px-3 py-2.5">
        <div className="truncate text-sm font-medium">{session?.organization.name}</div>
        <div className="mt-0.5 flex items-center gap-1.5 text-xs text-muted">
          <span className="capitalize">{session?.organization.plan} plan</span>
          {session?.organization.is_demo && <Badge tone="accent">Demo data</Badge>}
        </div>
      </div>
      <nav className="flex-1 space-y-5 overflow-y-auto px-3 pb-4" aria-label="Main">
        {items.map((group, gi) => (
          <div key={gi} className="space-y-0.5">
            {group.map((item) => (
              <NavLink key={item.to} to={item.to} end={item.to === "/"} onClick={onNavigate}
                className={({ isActive }) => clsx("flex items-center gap-3 rounded-lg px-3 py-2 text-sm transition-colors",
                  isActive ? "bg-accent-soft font-medium text-accent" : "text-muted hover:bg-subtle hover:text-fg")}>
                <item.icon className="size-4 shrink-0" />
                <span className="flex-1">{item.label}</span>
                {item.badge ? <span className="rounded-full bg-amber-500 px-1.5 text-[11px] font-semibold text-slate-950">{item.badge}</span> : null}
              </NavLink>
            ))}
          </div>
        ))}
      </nav>
    </div>
  );
}

export function AppShell({ children }: { children: ReactNode }) {
  const { session, logout, can } = useAuth();
  const { resolved, toggle } = useTheme();
  const [mobileOpen, setMobileOpen] = useState(false);
  const location = useLocation();
  const pending = useApi<{ items: unknown[] }>("/approvals?status=pending", { poll: () => true, interval: 15000 });
  useEffect(() => { void pending.reload(); }, [location.pathname]); // eslint-disable-line react-hooks/exhaustive-deps

  const groups: NavItem[][] = [
    [{ to: "/", label: "Dashboard", icon: LayoutDashboard }, { to: "/analytics", label: "Analytics", icon: BarChart3 }],
    [{ to: "/workflows", label: "Workflows", icon: GitBranch }, { to: "/agents", label: "AI agents", icon: Bot },
     { to: "/knowledge", label: "Knowledge base", icon: BookOpenText }],
    [{ to: "/executions", label: "Executions", icon: Activity },
     { to: "/approvals", label: "Approvals", icon: ClipboardCheck, badge: pending.data?.items.length },
     { to: "/audit", label: "Audit log", icon: ScrollText, permission: "audit:read" }],
    [{ to: "/team", label: "Team & access", icon: Users }, { to: "/settings", label: "Settings", icon: Settings }],
  ].map((g) => g.filter((i) => !i.permission || can(i.permission)));

  return (
    <div className="flex h-full">
      <aside className="hidden w-64 shrink-0 border-r border-line bg-surface lg:block"><Sidebar items={groups} /></aside>
      {mobileOpen && (
        <div className="fixed inset-0 z-40 lg:hidden">
          <div className="absolute inset-0 bg-slate-950/50" onClick={() => setMobileOpen(false)} />
          <aside className="absolute inset-y-0 left-0 w-72 border-r border-line bg-surface shadow-xl">
            <button aria-label="Close navigation" className="absolute right-3 top-4 rounded-md p-1.5 text-muted hover:bg-subtle" onClick={() => setMobileOpen(false)}><X className="size-4" /></button>
            <Sidebar items={groups} onNavigate={() => setMobileOpen(false)} />
          </aside>
        </div>
      )}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex h-16 items-center gap-3 border-b border-line bg-surface/85 px-4 backdrop-blur sm:px-6">
          <button aria-label="Open navigation" className="rounded-md p-2 text-muted hover:bg-subtle lg:hidden" onClick={() => setMobileOpen(true)}><Menu className="size-5" /></button>
          <div className="lg:hidden"><Logo /></div>
          <div className="ml-auto flex items-center gap-2">
            <button aria-label={`Switch to ${resolved === "dark" ? "light" : "dark"} theme`} onClick={toggle}
              className="rounded-lg p-2 text-muted hover:bg-subtle hover:text-fg">
              {resolved === "dark" ? <Sun className="size-4" /> : <Moon className="size-4" />}
            </button>
            <div className="mx-1 h-6 w-px bg-line" />
            <div className="flex items-center gap-2.5">
              <div className="grid size-8 place-items-center rounded-full bg-accent-soft text-xs font-semibold text-accent">{initials(session?.user.name ?? "")}</div>
              <div className="hidden text-right leading-tight sm:block">
                <div className="text-sm font-medium">{session?.user.name}</div>
                <div className="text-xs capitalize text-muted">{session?.user.role}</div>
              </div>
              <button aria-label="Sign out" title="Sign out" onClick={logout} className="rounded-lg p-2 text-muted hover:bg-subtle hover:text-fg"><LogOut className="size-4" /></button>
            </div>
          </div>
        </header>
        <main className="flex-1 overflow-y-auto">
          <div className="mx-auto w-full max-w-[1440px] px-4 py-6 sm:px-6 lg:px-8 lg:py-8">{children}</div>
        </main>
      </div>
    </div>
  );
}
