"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  BarChart3,
  Film,
  ListChecks,
  Menu,
  Send,
  Settings,
  Store,
  X,
} from "lucide-react";
import { apiFetch, type HealthInfo } from "@/lib/api";

const NAV_ITEMS = [
  { href: "/queue", label: "Queue & Topics", icon: ListChecks },
  { href: "/renders", label: "Renders & QC", icon: Film },
  { href: "/commerce", label: "Commerce & Pages", icon: Store },
  { href: "/publish", label: "Publish", icon: Send },
  { href: "/analytics", label: "DuckDB Hooks", icon: BarChart3 },
  { href: "/settings", label: "Settings", icon: Settings },
];

function BrandMark() {
  return (
    <svg
      width="26"
      height="26"
      viewBox="0 0 26 26"
      fill="none"
      aria-hidden="true"
      className="shrink-0"
    >
      <rect
        x="1"
        y="1"
        width="24"
        height="24"
        rx="6"
        stroke="#06B6D4"
        strokeWidth="1.75"
      />
      <path d="M10 8.5L18 13L10 17.5V8.5Z" fill="#06B6D4" />
    </svg>
  );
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
    const timer = setInterval(load, 8000);
    return () => {
      active = false;
      clearInterval(timer);
    };
  }, []);

  const navContent = (
    <div className="flex h-full flex-col justify-between p-4">
      <div>
        <Link
          href="/queue"
          onClick={() => setMobileOpen(false)}
          className="mb-6 flex items-center gap-3 rounded-md px-2 py-1.5 text-sm font-semibold tracking-tight text-[#F8FAFC]"
        >
          <BrandMark />
          <div className="leading-tight">
            <div>Projukti Reels</div>
            <div className="font-mono text-[11px] font-normal text-[#94A3B8]">
              M1 Studio • 1080×1920
            </div>
          </div>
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
                className={`flex min-h-[44px] items-center gap-3 rounded-md px-3 text-sm font-medium transition-colors ${
                  active
                    ? "bg-[#161F33] text-[#F8FAFC] border border-[#334155]"
                    : "text-[#94A3B8] hover:bg-[#101624] hover:text-[#F8FAFC] border border-transparent"
                }`}
              >
                <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
                <span>{item.label}</span>
              </Link>
            );
          })}
        </nav>
      </div>

      <div className="rounded-md border border-[#1E293B] bg-[#090D16] p-3 font-mono text-xs">
        <div className="flex items-center justify-between">
          <span className="text-[#94A3B8]">Engine</span>
          <span className={health ? "text-[#10B981]" : "text-[#F59E0B]"}>
            {health ? "ONLINE" : "CONNECTING"}
          </span>
        </div>
        <div className="mt-2 space-y-1 text-[11px] text-[#94A3B8]">
          <div className="flex justify-between">
            <span>Gemini API</span>
            <span className={health?.gemini_configured ? "text-[#10B981]" : "text-[#F59E0B]"}>
              {health?.gemini_configured ? "READY" : "KEY UNSET"}
            </span>
          </div>
          <div className="flex justify-between">
            <span>Ollama</span>
            <span className={health?.ollama?.running ? "text-[#10B981]" : "text-[#64748B]"}>
              {health?.ollama?.running ? health.ollama.configured_model : "FALLBACK"}
            </span>
          </div>
          <div className="flex justify-between">
            <span>Active Jobs</span>
            <span className="tabular-nums text-[#F8FAFC]">
              {health?.counts?.queued_jobs ?? 0}
            </span>
          </div>
        </div>
      </div>
    </div>
  );

  return (
    <div className="flex min-h-dvh flex-col lg:flex-row">
      {/* Desktop Rail */}
      <aside className="hidden w-60 shrink-0 border-r border-[#1E293B] bg-[#101624] lg:block">
        <div className="sticky top-0 h-dvh">{navContent}</div>
      </aside>

      {/* Mobile Topbar */}
      <header className="flex h-14 items-center justify-between border-b border-[#1E293B] bg-[#101624] px-4 lg:hidden">
        <Link href="/queue" className="flex items-center gap-2.5 text-sm font-semibold">
          <BrandMark />
          <span>Projukti Reels</span>
        </Link>
        <button
          type="button"
          onClick={() => setMobileOpen((v) => !v)}
          aria-label={mobileOpen ? "Close navigation menu" : "Open navigation menu"}
          aria-expanded={mobileOpen}
          className="flex h-11 w-11 items-center justify-center rounded-md border border-[#1E293B] bg-[#090D16] text-[#F8FAFC]"
        >
          {mobileOpen ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}
        </button>
      </header>

      {/* Mobile Drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-50 flex lg:hidden" role="dialog" aria-modal="true" aria-label="Navigation menu">
          <div className="w-64 border-r border-[#1E293B] bg-[#101624]">{navContent}</div>
          <button
            type="button"
            aria-label="Close navigation overlay"
            className="flex-1 bg-black/60"
            onClick={() => setMobileOpen(false)}
          />
        </div>
      )}

      {/* Main Content */}
      <main className="min-w-0 flex-1 px-4 py-5 sm:px-6 lg:px-8 lg:py-6">
        <div className="mx-auto max-w-6xl">{children}</div>
      </main>
    </div>
  );
}
