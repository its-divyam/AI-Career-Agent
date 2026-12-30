"use client";

import { useEffect, useState, useSyncExternalStore } from "react";
import Image from "next/image";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import clsx from "clsx";
import {
  clearToken,
  getAuthSnapshot,
  getServerAuthSnapshot,
  subscribeAuth,
} from "@/lib/auth";
import { api } from "@/lib/api";
import { Icon, type IconName } from "@/components/ui/Icon";

interface NavItem {
  href: string;
  label: string;
  icon: IconName;
}

const NAV_GROUPS: { label: string; items: NavItem[] }[] = [
  {
    label: "Overview",
    items: [{ href: "/dashboard", label: "Dashboard", icon: "dashboard" }],
  },
  {
    label: "Opportunities",
    items: [
      { href: "/jobs", label: "Jobs", icon: "radar" },
      { href: "/jobs/recommended", label: "Recommended", icon: "target" },
      { href: "/jobs/saved", label: "Saved", icon: "bookmark" },
      { href: "/applications", label: "Applications", icon: "briefcase" },
      { href: "/portals", label: "Connected Portals", icon: "globe" },
    ],
  },
  {
    label: "Career tools",
    items: [
      { href: "/upload", label: "Upload Resume", icon: "upload" },
      { href: "/skill-gap", label: "Skill Gap", icon: "crosshair" },
      { href: "/resume-studio", label: "Resume Studio", icon: "fileText" },
      { href: "/reports", label: "Reports", icon: "chart" },
    ],
  },
  {
    label: "Account",
    items: [
      { href: "/preferences", label: "Preferences", icon: "sliders" },
      { href: "/settings", label: "Settings", icon: "settings" },
    ],
  },
];

const ALL_ITEMS = NAV_GROUPS.flatMap((g) => g.items);

function isActive(pathname: string, href: string) {
  if (pathname === href) return true;
  if (!pathname.startsWith(`${href}/`)) return false;
  // A longer link (e.g. /jobs/recommended) wins over its prefix (/jobs).
  return !ALL_ITEMS.some(
    (other) =>
      other.href !== href &&
      (pathname === other.href || pathname.startsWith(`${other.href}/`))
  );
}

function Logo({ dark = false }: { dark?: boolean }) {
  return (
    <Link
      href="/"
      className="flex items-center gap-2.5 rounded-lg"
      aria-label="Skillgraph home"
    >
      <Image
        src="/logo.png"
        alt=""
        width={34}
        height={34}
        className="rounded-lg"
      />
      <span className="leading-tight">
        <span
          className={clsx(
            "block text-[15px] font-semibold tracking-tight",
            dark ? "text-white" : "text-ink-900"
          )}
        >
          Skillgraph
        </span>
        <span
          className={clsx(
            "block text-[10px] font-medium uppercase tracking-[0.14em]",
            dark ? "text-ink-400" : "text-ink-400"
          )}
        >
          AI Career Agent
        </span>
      </span>
    </Link>
  );
}

function NavList({ pathname, onNavigate }: { pathname: string; onNavigate?: () => void }) {
  return (
    <nav aria-label="Main" className="flex-1 space-y-6 overflow-y-auto px-3 py-5 scrollbar-slim">
      {NAV_GROUPS.map((group) => (
        <div key={group.label}>
          <p className="px-3 pb-2 text-[11px] font-semibold uppercase tracking-wider text-ink-500">
            {group.label}
          </p>
          <ul className="space-y-0.5">
            {group.items.map((item) => {
              const active = isActive(pathname, item.href);
              return (
                <li key={item.href}>
                  <Link
                    href={item.href}
                    onClick={onNavigate}
                    aria-current={active ? "page" : undefined}
                    className={clsx(
                      "group flex items-center gap-3 rounded-lg px-3 py-2 text-sm transition-colors",
                      active
                        ? "bg-white/10 font-medium text-white"
                        : "text-ink-300 hover:bg-white/5 hover:text-white"
                    )}
                  >
                    <Icon
                      name={item.icon}
                      size={17}
                      className={clsx(
                        "shrink-0 transition-colors",
                        active
                          ? "text-brand-300"
                          : "text-ink-400 group-hover:text-ink-200"
                      )}
                    />
                    <span className="truncate">{item.label}</span>
                    {active && (
                      <span
                        aria-hidden="true"
                        className="ml-auto h-1.5 w-1.5 rounded-full bg-brand-400"
                      />
                    )}
                  </Link>
                </li>
              );
            })}
          </ul>
        </div>
      ))}
    </nav>
  );
}

function SidebarFooter({ onLogout }: { onLogout: () => void }) {
  return (
    <div className="border-t border-white/5 p-3">
      <div className="flex items-center gap-3 rounded-lg px-2 py-2">
        <span
          aria-hidden="true"
          className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-brand-500/20 text-brand-300"
        >
          <Icon name="user" size={15} />
        </span>
        <div className="min-w-0 flex-1">
          <p className="truncate text-xs font-medium text-white">Signed in</p>
          <p className="truncate text-[11px] text-ink-400">Career workspace</p>
        </div>
        <button
          type="button"
          onClick={onLogout}
          title="Log out"
          aria-label="Logout"
          className="rounded-lg p-2 text-ink-400 transition-colors hover:bg-white/5 hover:text-rose-300"
        >
          <Icon name="logout" size={15} />
        </button>
      </div>
    </div>
  );
}

export default function Nav({ children }: { children?: React.ReactNode }) {
  const router = useRouter();
  const pathname = usePathname();
  // External store: no effect + setState, so no cascading render on nav.
  const loggedIn = useSyncExternalStore(
    subscribeAuth,
    getAuthSnapshot,
    getServerAuthSnapshot
  );
  const [menuOpen, setMenuOpen] = useState(false);
  const [unread, setUnread] = useState<number | null>(null);

  // Close the drawer whenever the route changes.
  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- a route change is an external navigation event
    setMenuOpen(false);
  }, [pathname]);

  // Notification badge; fails silently when the backend is not reachable.
  useEffect(() => {
    if (!loggedIn) return;
    let cancelled = false;
    void (async () => {
      try {
        const data = await api.notifications.unreadCount();
        if (!cancelled) setUnread(data.unread_count ?? 0);
      } catch {
        if (!cancelled) setUnread(null);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [loggedIn, pathname]);

  function handleLogout() {
    clearToken();
    setMenuOpen(false);
    router.push("/login");
  }

  /* ----------------------------------------------------------- marketing */
  if (!loggedIn) {
    return (
      <>
        <header className="sticky top-0 z-40 border-b border-ink-200/70 bg-white/85 backdrop-blur">
          <div className="mx-auto flex h-16 max-w-6xl items-center justify-between px-4 sm:px-6">
            <Logo />
            <nav aria-label="Account" className="flex items-center gap-1.5">
              <Link
                href="/login"
                aria-current={pathname === "/login" ? "page" : undefined}
                className="rounded-lg px-3.5 py-2 text-sm font-medium text-ink-600 transition-colors hover:bg-ink-100 hover:text-ink-900"
              >
                Login
              </Link>
              <Link
                href="/register"
                className="rounded-lg bg-brand-600 px-3.5 py-2 text-sm font-medium text-white shadow-sm transition-colors hover:bg-brand-700"
              >
                Register
              </Link>
            </nav>
          </div>
        </header>
        <main id="main">{children}</main>
      </>
    );
  }

  /* ----------------------------------------------------------- app shell */
  return (
    <div className="min-h-screen">
      {/* Desktop sidebar */}
      <aside className="fixed inset-y-0 left-0 z-40 hidden w-64 flex-col border-r border-white/5 bg-ink-950 lg:flex">
        <div className="flex h-16 shrink-0 items-center border-b border-white/5 px-5">
          <Logo dark />
        </div>
        <NavList pathname={pathname} />
        <SidebarFooter onLogout={handleLogout} />
      </aside>

      {/* Mobile drawer (sits below the sticky topbar, whose trigger stays
          clickable so it can double as the close button) */}
      {menuOpen && (
        <div id="mobile-menu" className="fixed inset-0 z-50 lg:hidden">
          <div
            aria-hidden="true"
            onClick={() => setMenuOpen(false)}
            className="absolute inset-0 bg-ink-950/60 backdrop-blur-sm"
          />
          <div className="absolute inset-y-0 left-0 flex w-72 max-w-[85vw] flex-col bg-ink-950 pt-16 shadow-2xl animate-slide-in-left">
            <NavList pathname={pathname} onNavigate={() => setMenuOpen(false)} />
            <SidebarFooter onLogout={handleLogout} />
          </div>
        </div>
      )}

      {/* Content column */}
      <div className="flex min-h-screen flex-col lg:pl-64">
        <header className="sticky top-0 z-[60] border-b border-ink-200/80 bg-white/85 backdrop-blur">
          <div className="flex h-16 items-center gap-2 px-4 sm:gap-3 sm:px-6 lg:px-8">
            {/* Mobile trigger */}
            <button
              type="button"
              onClick={() => setMenuOpen((o) => !o)}
              aria-expanded={menuOpen}
              aria-controls="mobile-menu"
              aria-label={menuOpen ? "Close menu" : "Open menu"}
              className="rounded-lg p-2 text-ink-600 transition-colors hover:bg-ink-100 hover:text-ink-900 lg:hidden"
            >
              <Icon name={menuOpen ? "close" : "menu"} size={19} />
            </button>

            {/* Compact logo on mobile */}
            <span className="lg:hidden">
              <Logo />
            </span>

            <div className="flex-1" />

            <Link
              href="/upload"
              className="hidden items-center gap-1.5 rounded-lg bg-brand-600 px-3.5 py-2 text-sm font-medium text-white shadow-sm transition-colors hover:bg-brand-700 sm:inline-flex"
            >
              <Icon name="plus" size={15} />
              Upload resume
            </Link>

            <Link
              href="/settings"
              aria-label="Notifications"
              title="Notifications"
              className="relative rounded-lg p-2 text-ink-500 transition-colors hover:bg-ink-100 hover:text-ink-900"
            >
              <Icon name="bell" size={18} />
              {unread != null && unread > 0 && (
                <span className="tnum absolute -right-0.5 -top-0.5 flex h-4 min-w-4 items-center justify-center rounded-full bg-rose-500 px-1 text-[10px] font-semibold leading-none text-white">
                  {unread > 99 ? "99+" : unread}
                </span>
              )}
            </Link>

            <span
              aria-hidden="true"
              className="ml-1 hidden h-8 w-8 items-center justify-center rounded-full bg-brand-50 text-brand-700 ring-1 ring-brand-200 sm:flex"
              title="Account"
            >
              <Icon name="user" size={15} />
            </span>
          </div>
        </header>

        <main
          id="main"
          className="mx-auto w-full max-w-6xl flex-1 px-4 py-8 sm:px-6 lg:px-8"
        >
          {children}
        </main>

        <footer className="border-t border-ink-200/70 py-4">
          <p className="px-4 text-center text-xs text-ink-400 sm:px-6 lg:px-8">
            Skillgraph · Your AI career agent — resumes, skill gaps, job
            discovery and applications in one place.
          </p>
        </footer>
      </div>
    </div>
  );
}
