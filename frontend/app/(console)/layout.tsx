"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { api, apiBase, getToken, setToken } from "@/lib/api";
import { LiveProvider, useLive } from "@/lib/live";
import { StatusPill } from "@/components/StatusPill";

const NAV = [
  { href: "/", label: "Control" },
  { href: "/models", label: "Models" },
  { href: "/providers", label: "Providers" },
  { href: "/settings", label: "Settings" },
];

const TITLES: Record<string, string> = {
  "/": "Control",
  "/models": "Models",
  "/providers": "Providers",
  "/settings": "Settings",
};

function TopBar() {
  const pathname = usePathname();
  const { connected } = useLive();
  return (
    <header className="topbar">
      <h1>{TITLES[pathname] ?? "ROVA"}</h1>
      <div className="row">
        <span className={connected ? "linkstate" : "linkstate down"} role="status">
          {connected ? "Live link to backend" : `Backend not reachable at ${apiBase()}`}
        </span>
        <StatusPill />
      </div>
    </header>
  );
}

export default function ConsoleLayout({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const [ready, setReady] = useState(false);

  useEffect(() => {
    if (!getToken()) window.location.href = "/login";
    else setReady(true);
  }, []);

  async function logout() {
    try {
      await api("/auth/logout", { method: "POST" });
    } catch {
      /* already logged out */
    }
    setToken(null);
    window.location.href = "/login";
  }

  if (!ready) return null;

  return (
    <LiveProvider>
      <div className="shell">
        <nav className="nav" aria-label="Console sections">
          <div className="brand">
            <strong>ROVA</strong>
            <span>console</span>
          </div>
          {NAV.map((item) => (
            <Link key={item.href} href={item.href} aria-current={pathname === item.href ? "page" : undefined}>
              {item.label}
            </Link>
          ))}
          <div className="spacer" />
          <button className="link" onClick={logout}>Log out</button>
        </nav>
        <div className="main">
          <TopBar />
          <main className="content">{children}</main>
        </div>
      </div>
    </LiveProvider>
  );
}
