"use client";

import { useState, useSyncExternalStore } from "react";
import Image from "next/image";
import Link from "next/link";
import { useRouter, usePathname } from "next/navigation";
import clsx from "clsx";
import {
  clearToken,
  getAuthSnapshot,
  getServerAuthSnapshot,
  subscribeAuth,
} from "@/lib/auth";

const LINKS = [
  { href: "/dashboard", label: "Dashboard" },
  { href: "/jobs", label: "Jobs" },
  { href: "/jobs/recommended", label: "Recommended" },
  { href: "/jobs/saved", label: "Saved" },
  { href: "/applications", label: "Applications" },
  { href: "/resume-studio", label: "Resume Studio" },
  { href: "/preferences", label: "Preferences" },
  { href: "/reports", label: "Reports" },
  { href: "/settings", label: "Settings" },
  { href: "/upload", label: "Upload Resume" },
];

function isActive(pathname: string, href: string) {
  return pathname === href || pathname.startsWith(`${href}/`);
}

export default function Nav() {
  const router = useRouter();
  const pathname = usePathname();
  // External store: no effect + setState, so no cascading render on nav.
  const loggedIn = useSyncExternalStore(
    subscribeAuth,
    getAuthSnapshot,
    getServerAuthSnapshot
  );
  const [menuOpen, setMenuOpen] = useState(false);

  function handleLogout() {
    clearToken();
    setMenuOpen(false);
    router.push("/login");
  }

  return (
    <header className="sticky top-0 z-40 border-b border-gray-200 bg-white/90 backdrop-blur">
      <nav
        aria-label="Main"
        className="mx-auto flex max-w-7xl items-center justify-between px-4 py-3"
      >
        <Link
          href="/"
          className="flex items-center gap-2 rounded-lg"
          aria-label="Skillgraph home"
        >
          <Image
            src="/logo.png"
            alt=""
            width={36}
            height={36}
            className="rounded"
          />
          <span className="text-xl font-bold tracking-tight text-indigo-900">
            Skillgraph
          </span>
        </Link>

        {/* Desktop links */}
        <div className="hidden flex-wrap items-center justify-end gap-1 text-sm md:flex">
          {loggedIn ? (
            <>
              {LINKS.map((l) => {
                const active = isActive(pathname, l.href);
                return (
                  <Link
                    key={l.href}
                    href={l.href}
                    aria-current={active ? "page" : undefined}
                    className={clsx(
                      "whitespace-nowrap rounded-lg px-2.5 py-1.5 transition-colors lg:px-3",
                      active
                        ? "bg-indigo-50 font-medium text-indigo-700"
                        : "text-gray-600 hover:bg-gray-100 hover:text-gray-900"
                    )}
                  >
                    {l.label}
                  </Link>
                );
              })}
              <button
                type="button"
                onClick={handleLogout}
                className="ml-2 rounded-lg px-3 py-1.5 text-gray-500 transition-colors hover:bg-rose-50 hover:text-rose-600"
              >
                Logout
              </button>
            </>
          ) : (
            <>
              <Link
                href="/login"
                aria-current={pathname === "/login" ? "page" : undefined}
                className="rounded-lg px-3 py-1.5 text-gray-600 transition-colors hover:bg-gray-100 hover:text-gray-900"
              >
                Login
              </Link>
              <Link
                href="/register"
                className="rounded-lg bg-indigo-900 px-3 py-1.5 font-medium text-white transition-colors hover:bg-indigo-800"
              >
                Register
              </Link>
            </>
          )}
        </div>

        {/* Mobile trigger */}
        <button
          type="button"
          onClick={() => setMenuOpen((o) => !o)}
          aria-expanded={menuOpen}
          aria-controls="mobile-menu"
          aria-label={menuOpen ? "Close menu" : "Open menu"}
          className="rounded-lg p-2 text-gray-600 hover:bg-gray-100 md:hidden"
        >
          <span aria-hidden="true" className="block text-lg leading-none">
            {menuOpen ? "✕" : "☰"}
          </span>
        </button>
      </nav>

      {/* Mobile panel */}
      {menuOpen && (
        <div id="mobile-menu" className="border-t border-gray-100 bg-white md:hidden">
          <div className="mx-auto flex max-w-7xl flex-col gap-1 px-4 py-3 text-sm">
            {loggedIn ? (
              <>
                {LINKS.map((l) => {
                  const active = isActive(pathname, l.href);
                  return (
                    <Link
                      key={l.href}
                      href={l.href}
                      onClick={() => setMenuOpen(false)}
                      aria-current={active ? "page" : undefined}
                      className={clsx(
                        "rounded-lg px-3 py-2",
                        active
                          ? "bg-indigo-50 font-medium text-indigo-700"
                          : "text-gray-700 hover:bg-gray-50"
                      )}
                    >
                      {l.label}
                    </Link>
                  );
                })}
                <button
                  type="button"
                  onClick={handleLogout}
                  className="rounded-lg px-3 py-2 text-left text-rose-600 hover:bg-rose-50"
                >
                  Logout
                </button>
              </>
            ) : (
              <>
                <Link
                  href="/login"
                  onClick={() => setMenuOpen(false)}
                  className="rounded-lg px-3 py-2 text-gray-700 hover:bg-gray-50"
                >
                  Login
                </Link>
                <Link
                  href="/register"
                  onClick={() => setMenuOpen(false)}
                  className="rounded-lg bg-indigo-900 px-3 py-2 text-center font-medium text-white"
                >
                  Register
                </Link>
              </>
            )}
          </div>
        </div>
      )}
    </header>
  );
}
