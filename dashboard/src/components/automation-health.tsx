"use client";

import React, { useCallback, useEffect, useState } from "react";
import {
  Activity,
  AlertTriangle,
  ArrowDownUp,
  CalendarClock,
  CheckCircle2,
  DatabaseBackup,
  Gauge,
  Loader2,
  RefreshCw,
  TriangleAlert,
} from "lucide-react";
import { apiFetch } from "@/lib/api";

/* ---------- loosely typed automation-health payload ---------- */

interface HealthQueue {
  queued: number;
  running: number;
  failed_24h: number;
  oldest_queued_seconds?: number | null;
  oldest_queued_label?: string;
}

interface HealthBackup {
  outcome: string;
  available: boolean;
  stale?: boolean | null;
  age_hours?: number | null;
  last_run_at?: string;
  last_success_at?: string;
  error?: string;
  status?: string;
  backup_id?: string;
  duckdb_status?: string;
}

interface HealthIssue {
  key: string;
  severity: "ok" | "info" | "warn" | "danger";
  message: string;
}

interface HealthScale {
  status: string;
  label: string;
  summary: string;
  note?: string;
  recommend_managed_queue: boolean;
  measured: { [k: string]: unknown };
  thresholds?: { [k: string]: unknown };
}

interface HealthFailure {
  id?: number;
  destination_name?: string;
  platform?: string;
  error?: string;
  error_message?: string;
  published_at?: string;
  created_at?: string;
  [k: string]: unknown;
}

interface AutomationHealth {
  status: string;
  generated_at: string;
  timezone: string;
  queue: HealthQueue;
  scheduler: {
    status: string;
    autopilot: { status: string; enabled_rules: number; enabled_slots: number; next_slot?: { slot?: string; in_seconds?: number; at?: string } };
    scheduled_publications: { count: number; queued: number; overdue: boolean; next_due_at?: string | null; status: string };
  };
  backup: HealthBackup;
  publish_failures: {
    status: string;
    total: number;
    failed_24h: number;
    failed_7d: number;
    undated: number;
    by_error_type?: { [k: string]: number };
  };
  scale_gate: HealthScale;
  trends: { status: string; last_sync_at?: string; age_hours?: number | null };
  auto_produce: { status: string; interval_hours?: string; daily_target?: string; today_count?: number };
  issues: HealthIssue[];
  recent_failures: HealthFailure[];
  warnings?: string[];
}

function formatAge(seconds?: number | null): string {
  if (seconds === undefined || seconds === null || Number.isNaN(Number(seconds))) return "—";
  const s = Math.max(0, Math.floor(Number(seconds)));
  if (s < 60) return `${s}s`;
  if (s < 3600) return `${Math.floor(s / 60)}m`;
  if (s < 86400) return `${Math.floor(s / 3600)}h ${Math.floor((s % 3600) / 60)}m`;
  return `${Math.floor(s / 86400)}d`;
}

function formatTime(iso?: string): string {
  if (!iso) return "—";
  const ts = Date.parse(iso);
  if (!Number.isFinite(ts)) return "—";
  return new Date(ts).toLocaleString([], { hour: "2-digit", minute: "2-digit", day: "2-digit", month: "2-digit" });
}

function statusTone(severity: string): string {
  switch (severity) {
    case "danger":
      return "border-[var(--status-danger)]/45 bg-[var(--status-danger-bg)] text-[var(--status-danger-text)]";
    case "warn":
      return "border-[var(--status-warn)]/40 bg-[var(--status-warn-bg)] text-[var(--status-warn-text)]";
    case "ok":
      return "border-[var(--status-ok)]/40 bg-[var(--status-ok-bg)] text-[var(--status-ok-text)]";
    default:
      return "border-border bg-secondary text-muted-foreground";
  }
}

function Card({
  title,
  icon,
  children,
}: {
  title: string;
  icon: React.ReactNode;
  children: React.ReactNode;
}) {
  return (
    <section
      aria-label={title}
      className="rounded-2xl border border-border bg-card p-4 shadow-xs"
    >
      <div className="mb-3 flex items-center gap-2 text-[13px] font-semibold text-foreground">
        <span className="flex h-7 w-7 items-center justify-center rounded-lg bg-secondary text-primary">
          {icon}
        </span>
        <h2 className="tracking-tight">{title}</h2>
      </div>
      {children}
    </section>
  );
}

function Metric({ label, value }: { label: string; value: React.ReactNode }) {
  return (
    <div className="min-w-0">
      <div className="text-[11px] font-medium uppercase tracking-wide text-muted-foreground">{label}</div>
      <div className="mt-0.5 truncate font-mono text-[15px] font-semibold tabular-nums text-foreground">{value}</div>
    </div>
  );
}

export function AutomationHealth() {
  const [data, setData] = useState<AutomationHealth | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [expandedFailures, setExpandedFailures] = useState(false);

  const load = useCallback(() => {
    apiFetch<AutomationHealth>("/api/automation-health")
      .then((d) => {
        setData(d);
        setError(null);
      })
      .catch((err: unknown) => setError(err instanceof Error ? err.message : "Failed to load health"))
      .finally(() => setLoading(false));
  }, []);

  useEffect(() => {
    load();
    const timer = setInterval(load, 15000);
    return () => clearInterval(timer);
  }, [load]);

  if (loading && !data) {
    return (
      <div role="status" className="flex min-h-[240px] items-center justify-center gap-2 text-sm text-muted-foreground">
        <Loader2 className="h-4 w-4 animate-spin text-primary" aria-hidden="true" />
        Checking studio automation health…
      </div>
    );
  }

  if (error && !data) {
    return (
      <div role="alert" className="flex min-h-[240px] items-center justify-center gap-2 rounded-xl border border-[var(--status-danger)]/40 bg-[var(--status-danger-bg)] px-4 py-3 text-sm text-[var(--status-danger-text)]">
        <TriangleAlert className="h-4 w-4 shrink-0" aria-hidden="true" />
        {error}
      </div>
    );
  }

  if (!data) return null;

  const overall = data.status || (data.issues?.some((i) => i.severity === "danger") ? "danger" : "ok");
  const issueCount = data.issues?.length ?? 0;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <span
            className={`inline-flex items-center gap-2 rounded-full border px-3 py-1.5 text-xs font-semibold ${statusTone(overall)}`}
          >
            {overall === "ok" ? <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" /> : <AlertTriangle className="h-3.5 w-3.5" aria-hidden="true" />}
            Studio {String(overall).toUpperCase()}
          </span>
          <span className="font-mono text-[11px] text-muted-foreground">
            updated {formatTime(data.generated_at)} · {data.timezone}
          </span>
        </div>
        <button
          type="button"
          onClick={load}
          className="inline-flex min-h-[40px] items-center gap-1.5 rounded-lg border border-border bg-card px-3 text-xs font-medium text-muted-foreground hover:text-foreground"
        >
          <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" /> Refresh
        </button>
      </div>

      {issueCount > 0 && (
        <section aria-label="Automation issues" className="space-y-2">
          {data.issues.map((issue) => (
            <div
              key={issue.key}
              role={issue.severity === "danger" ? "alert" : "status"}
              className={`rounded-xl border px-3.5 py-2.5 text-[13px] ${statusTone(issue.severity)}`}
            >
              {issue.message}
            </div>
          ))}
        </section>
      )}

      <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3">
        <Card title="Queue" icon={<ArrowDownUp className="h-4 w-4" aria-hidden="true" />}>
          <div className="grid grid-cols-2 gap-3">
            <Metric label="Queued" value={data.queue?.queued ?? 0} />
            <Metric label="Running" value={data.queue?.running ?? 0} />
            <Metric label="Failed 24h" value={data.queue?.failed_24h ?? 0} />
            <Metric label="Oldest queued" value={formatAge(data.queue?.oldest_queued_seconds)} />
          </div>
        </Card>

        <Card title="Scheduler" icon={<CalendarClock className="h-4 w-4" aria-hidden="true" />}>
          <div className="grid grid-cols-2 gap-3">
            <Metric label="Auto rules" value={data.scheduler?.autopilot?.enabled_rules ?? 0} />
            <Metric label="Slots today" value={data.scheduler?.autopilot?.enabled_slots ?? 0} />
            <Metric label="Next slot" value={data.scheduler?.autopilot?.next_slot?.slot || "—"} />
            <Metric label="In" value={formatAge(data.scheduler?.autopilot?.next_slot?.in_seconds)} />
          </div>
          <div className="mt-3 border-t border-border pt-2 text-[12px] text-muted-foreground">
            Scheduled publications: <span className="font-mono tabular-nums text-foreground">{data.scheduler?.scheduled_publications?.count ?? 0}</span>
            {data.scheduler?.scheduled_publications?.overdue ? (
              <span className="ml-1.5 text-[var(--status-danger-text)]">overdue!</span>
            ) : null}
          </div>
        </Card>

        <Card title="Backup" icon={<DatabaseBackup className="h-4 w-4" aria-hidden="true" />}>
          <div className="grid grid-cols-2 gap-3">
            <Metric label="Outcome" value={data.backup?.outcome || (data.backup?.available ? "pending" : "never")} />
            <Metric label="Last run" value={formatTime(data.backup?.last_run_at)} />
            <Metric label="Age" value={data.backup?.age_hours === null || data.backup?.age_hours === undefined ? "—" : `${data.backup.age_hours.toFixed(1)}h`} />
            <Metric label="DuckDB" value={data.backup?.duckdb_status || "—"} />
          </div>
          {data.backup?.error ? (
            <p className="mt-2 break-words text-[12px] text-[var(--status-danger-text)]">{data.backup.error}</p>
          ) : null}
        </Card>

        <Card title="Scale Gate" icon={<Gauge className="h-4 w-4" aria-hidden="true" />}>
          <div className={`inline-flex rounded-full border px-2.5 py-0.5 text-[11px] font-semibold ${statusTone(data.scale_gate?.status || "info")}`}>
            {data.scale_gate?.recommend_managed_queue ? "Managed queue recommended" : "Stays on local queue"}
          </div>
          <p className="mt-2 text-[12px] leading-relaxed text-muted-foreground">{data.scale_gate?.summary || data.scale_gate?.label || "No scale measurement yet."}</p>
          {data.scale_gate?.note ? <p className="mt-1 text-[11px] text-muted-foreground">{data.scale_gate.note}</p> : null}
        </Card>

        <Card title="Trends & Auto-Produce" icon={<Activity className="h-4 w-4" aria-hidden="true" />}>
          <div className="grid grid-cols-2 gap-3">
            <Metric label="Trends sync" value={data.trends?.status || "unknown"} />
            <Metric label="Trends age" value={data.trends?.age_hours === null || data.trends?.age_hours === undefined ? "—" : `${data.trends.age_hours.toFixed(1)}h`} />
            <Metric label="Interval" value={data.auto_produce?.interval_hours ? `${data.auto_produce.interval_hours}h` : "off"} />
            <Metric label="Target today" value={data.auto_produce?.daily_target ? `${data.auto_produce.today_count ?? 0}/${data.auto_produce.daily_target}` : "off"} />
          </div>
        </Card>

        <Card title="Publish Failures" icon={<AlertTriangle className="h-4 w-4" aria-hidden="true" />}>
          <div className="grid grid-cols-2 gap-3">
            <Metric label="Total" value={data.publish_failures?.total ?? 0} />
            <Metric label="Undated" value={data.publish_failures?.undated ?? 0} />
            <Metric label="24h" value={data.publish_failures?.failed_24h ?? 0} />
            <Metric label="7d" value={data.publish_failures?.failed_7d ?? 0} />
          </div>
          {data.recent_failures && data.recent_failures.length > 0 && (
            <div className="mt-3 border-t border-border pt-2">
              <button
                type="button"
                onClick={() => setExpandedFailures((v) => !v)}
                aria-expanded={expandedFailures}
                className="text-[12px] font-medium text-primary"
              >
                {expandedFailures ? "Hide" : "Show"} recent failures ({data.recent_failures.length})
              </button>
              {expandedFailures && (
                <ul className="mt-2 space-y-1.5">
                  {data.recent_failures.map((f, i) => (
                    <li key={String(f.id ?? i)} className="rounded-lg bg-secondary/60 px-2.5 py-2 text-[11px] leading-snug text-muted-foreground">
                      <span className="font-mono text-foreground">{f.destination_name || f.platform || "unknown"}</span>
                      <span className="block break-words">{String(f.error || f.error_message || "").slice(0, 120)}</span>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}
        </Card>
      </div>

      {data.warnings && data.warnings.length > 0 && (
        <p className="text-[12px] text-muted-foreground" role="status">
          Warnings: {data.warnings.join(" · ")}
        </p>
      )}
    </div>
  );
}
