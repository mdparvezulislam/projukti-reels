"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  BarChart3,
  Film,
  ListChecks,
  Menu,
  Moon,
  Send,
  Settings,
  Store,
  Sun,
  TrendingUp,
  X,
} from "lucide-react";
import { apiFetch, type HealthInfo } from "@/lib/api";

const NAV_ITEMS = [
  { href: "/queue", label: "Queue", icon: ListChecks },
  { href: "/trends", label: "Trending", icon: TrendingUp },
  { href: "/renders", label: "Renders", icon: Film },
  { href: "/commerce", label: "Commerce", icon: Store },
  { href: "/publish", label: "Publish", icon: Send },
  { href: "/analytics", label: "Analytics", icon: BarChart3 },
  { href: "/settings", label: "Settings", icon: Settings },
];

function BrandMark() {
  return (
    <span className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-primary text-primary-foreground shadow-xs">
      <svg width="16" height="16" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
        <path d="M8 5.5v13l11-6.5L8 5.5z" />
      </svg>
    </span>
  );
}

function toggleColorTheme() {
  const root = document.documentElement;
  const nextDark = !root.classList.contains("dark");
  root.classList.toggle("dark", nextDark);
  const meta = document.querySelector('meta[name="color-scheme"]');
  if (meta) {
    meta.setAttribute("content", nextDark ? "dark" : "light");
  }
  try {
    localStorage.setItem("projukti-theme", nextDark ? "dark" : "light");
  } catch {
    // ignore storage restriction
  }
}

export function StudioShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const [mobileOpen, setMobileOpen] = useState(false);
  const [health, setHealth] = useState<HealthInfo | null>(null);

  useEffect(() => {
    let active = true;
    const load = () => {
      apiFetch<HealthInfo>("/api/health")
        .then((d) => {
          if (active) setHealth(d);
        })
        .catch(() => {
          if (active) setHealth(null);
        });
    };
    load();
    const timer = setInterval(load, 15000);
    return () => {
      active = false;
      clearInterval(timer);
    };
  }, []);

  const studioName = health?.studio_name || health?.defaults?.studio_name || "Projukti Reels";

  const navContent = (
    <div className="flex h-full flex-col justify-between p-4">
      <div>
        <Link
          href="/queue"
          onClick={() => setMobileOpen(false)}
          className="mb-6 flex items-center gap-2.5 rounded-xl px-2 py-1.5 text-[15px] font-semibold tracking-tight text-foreground transition-colors hover:bg-secondary"
        >
          <BrandMark />
          <span className="truncate">{studioName}</span>
        </Link>

        <nav aria-label="Studio navigation" className="space-y-1">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            const active =
              pathname === item.href ||
              (item.href === "/queue" && pathname.startsWith("/studio"));
            return (
              <Link
                key={item.href}
                href={item.href}
                onClick={() => setMobileOpen(false)}
                className={`flex min-h-[44px] items-center gap-3 rounded-xl px-3.5 text-sm transition-colors ${
                  active
                    ? "bg-[var(--primary-soft)] font-semibold text-[var(--primary-soft-text)]"
                    : "font-medium text-muted-foreground hover:bg-secondary hover:text-foreground"
                }`}
              >
                <Icon
                  className={`h-[18px] w-[18px] shrink-0 ${active ? "text-primary" : ""}`}
                  aria-hidden="true"
                />
                <span>{item.label}</span>
              </Link>
            );
          })}
        </nav>
      </div>

      <div className="space-y-2.5">
        <button
          type="button"
          onClick={toggleColorTheme}
          className="flex min-h-[40px] w-full items-center justify-between rounded-xl border border-border bg-secondary/60 px-3 text-xs font-medium text-foreground transition-colors hover:bg-secondary"
        >
          <span className="flex items-center gap-2 dark:hidden">
            <Moon className="h-3.5 w-3.5 text-muted-foreground" aria-hidden="true" />
            Switch to Dark UI
          </span>
          <span className="hidden items-center gap-2 dark:flex">
            <Sun className="h-3.5 w-3.5 text-[var(--status-warn-text)]" aria-hidden="true" />
            Switch to Light UI
          </span>
          <span className="rounded-md border border-border bg-card px-1.5 py-0.5 font-mono text-[10px] text-muted-foreground">
            <span className="dark:hidden">Light</span>
            <span className="hidden dark:inline">Dark</span>
          </span>
        </button>

        <div className="rounded-xl border border-border bg-secondary/50 px-3 py-2.5 font-mono text-[11px] text-muted-foreground">
          <div className="flex items-center justify-between">
            <span className="flex items-center gap-1.5 font-medium text-foreground">
              <span
                className={`h-2 w-2 rounded-full ${
                  health ? "bg-[var(--status-ok)]" : "bg-[var(--status-warn)]"
                }`}
              />
              {health ? "Studio Online" : "Connecting"}
            </span>
            <span className="tabular-nums text-foreground">
              {health?.counts?.queued_jobs ?? 0} jobs
            </span>
          </div>
          <div className="mt-1.5 flex items-center justify-between text-[10px]">
            <span
              className={
                health?.gemini_configured
                  ? "text-[var(--status-ok-text)]"
                  : "text-[var(--status-warn-text)]"
              }
            >
              Gemini {health?.gemini_configured ? "Ready" : "—"}
            </span>
            <span className={health?.ollama?.running ? "text-primary" : "text-muted-foreground"}>
              {health?.ollama?.running ? health.ollama.configured_model : "Ollama Off"}
            </span>
          </div>
        </div>
      </div>
    </div>
  );

  return (
    <div className="flex min-h-dvh flex-col lg:flex-row">
      {/* Desktop Rail */}
      <aside className="hidden w-60 shrink-0 border-r border-border bg-card lg:block">
        <div className="sticky top-0 h-dvh">{navContent}</div>
      </aside>

      {/* Mobile Topbar */}
      <header className="sticky top-0 z-30 flex h-14 items-center justify-between border-b border-border bg-card/95 px-4 backdrop-blur-md lg:hidden">
        <Link href="/queue" className="flex items-center gap-2.5 text-sm font-semibold text-foreground">
          <BrandMark />
          <span className="truncate">{studioName}</span>
        </Link>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={toggleColorTheme}
            aria-label="Toggle Light/Dark theme"
            className="flex h-10 w-10 items-center justify-center rounded-xl border border-border bg-secondary text-foreground"
          >
            <Moon className="h-4 w-4 dark:hidden" aria-hidden="true" />
            <Sun className="hidden h-4 w-4 dark:block" aria-hidden="true" />
          </button>
          <button
            type="button"
            onClick={() => setMobileOpen((v) => !v)}
            aria-label={mobileOpen ? "Close navigation menu" : "Open navigation menu"}
            aria-expanded={mobileOpen}
            className="flex h-10 w-10 items-center justify-center rounded-xl border border-border bg-secondary text-foreground"
          >
            {mobileOpen ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}
          </button>
        </div>
      </header>

      {/* Mobile Drawer */}
      {mobileOpen && (
        <div
          className="fixed inset-0 z-50 flex lg:hidden"
          role="dialog"
          aria-modal="true"
          aria-label="Navigation menu"
        >
          <div className="w-64 border-r border-border bg-card shadow-lg">{navContent}</div>
          <button
            type="button"
            aria-label="Close navigation overlay"
            className="flex-1 bg-black/30 backdrop-blur-[1px]"
            onClick={() => setMobileOpen(false)}
          />
        </div>
      )}

      {/* Main Content */}
      <main className="min-w-0 flex-1 px-4 py-5 sm:px-6 lg:px-8 lg:py-7">
        <div className="mx-auto max-w-6xl">{children}</div>
      </main>
    </div>
  );
}
