"use client";

import React, { useCallback, useEffect, useState } from "react";
import { RefreshCw } from "lucide-react";
import { apiFetch, type AnalyticsResponse } from "@/lib/api";
import { Button } from "@/components/ui/button";

export default function AnalyticsPage() {
  const [data, setData] = useState<AnalyticsResponse | null>(null);
  const [syncing, setSyncing] = useState(false);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");

  const load = useCallback(() => {
    apiFetch<AnalyticsResponse>("/api/analytics")
      .then((d) => {
        setData(d);
        setError("");
      })
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load DuckDB analytics"));
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  async function handleSync() {
    setSyncing(true);
    setNotice("");
    setError("");
    try {
      const res = await apiFetch<{ checked: number; synced: number }>("/api/publish/sync-insights", {
        method: "POST",
      });
      setNotice(`Synced ${res.synced}/${res.checked} live Facebook Reel insight(s).`);
      load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Insights sync failed");
    } finally {
      setSyncing(false);
    }
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border pb-4">
        <div>
          <h1 className="text-[22px] font-semibold tracking-tight text-foreground">
            Analytics
          </h1>
          <p className="text-xs text-muted-foreground">
            DuckDB hook candidates &amp; Facebook Reels reach telemetry
          </p>
        </div>

        <Button
          type="button"
          variant="outline"
          disabled={syncing}
          onClick={handleSync}
          className="min-h-[40px] border-border bg-card text-xs text-foreground hover:bg-secondary"
        >
          <RefreshCw className={`mr-1.5 h-3.5 w-3.5 ${syncing ? "animate-spin" : ""}`} />
          Sync Reach
        </Button>
      </div>

      {notice && (
        <div role="status" className="rounded-md border border-[var(--status-ok)]/40 bg-[var(--status-ok-bg)] px-4 py-2.5 text-sm text-[var(--status-ok-text)]">
          {notice}
        </div>
      )}
      {error && (
        <div role="alert" className="rounded-md border border-[var(--status-danger)]/40 bg-[var(--status-danger-bg)] px-4 py-2.5 text-sm text-[var(--status-danger-text)]">
          {error}
        </div>
      )}

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
        <div className="rounded-xl border border-border bg-card px-5 py-4 shadow-xs">
          <div className="text-sm font-medium text-muted-foreground">Subtitle Corpus</div>
          <div className="mt-1.5 font-mono text-3xl font-semibold tabular-nums text-foreground">
            {data?.corpus?.subtitles ?? 0}
          </div>
        </div>
        <div className="rounded-xl border border-border bg-card px-5 py-4 shadow-xs">
          <div className="text-sm font-medium text-muted-foreground">Word Candidates</div>
          <div className="mt-1.5 font-mono text-3xl font-semibold tabular-nums text-primary">
            {data?.corpus?.word_candidates ?? 0}
          </div>
        </div>
        <div className="rounded-xl border border-border bg-card px-5 py-4 shadow-xs">
          <div className="text-sm font-medium text-muted-foreground">Reach Records</div>
          <div className="mt-1.5 font-mono text-3xl font-semibold tabular-nums text-[var(--status-ok-text)]">
            {data?.corpus?.reach_metrics ?? 0}
          </div>
        </div>
      </div>

      {/* Facebook Reels Reach by Hook Framework */}
      {data?.reach && data.reach.by_hook.length > 0 && (
        <div className="grid gap-4 lg:grid-cols-2">
          <div className="overflow-x-auto rounded-xl shadow-xs-xl shadow-xs border border-border bg-card">
            <div className="border-b border-border px-4 py-3 text-sm font-semibold text-foreground">
              Reach by Hook Framework
            </div>
            <table className="w-full border-collapse text-left text-sm">
              <thead>
                <tr className="border-b border-border text-xs text-muted-foreground">
                  <th className="px-4 py-2.5">Framework</th>
                  <th className="px-3 py-2.5 text-right">Posts</th>
                  <th className="px-3 py-2.5 text-right">Plays</th>
                  <th className="px-4 py-2.5 text-right">Avg Reach</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {data.reach.by_hook.map((row) => (
                  <tr key={row.hook_framework}>
                    <td className="px-4 py-2.5 font-mono text-xs text-foreground">
                      {row.hook_framework}
                    </td>
                    <td className="px-3 py-2.5 text-right font-mono tabular-nums text-muted-foreground">
                      {row.posts}
                    </td>
                    <td className="px-3 py-2.5 text-right font-mono tabular-nums text-foreground/85">
                      {row.total_plays}
                    </td>
                    <td className="px-4 py-2.5 text-right font-mono tabular-nums text-[var(--status-ok-text)]">
                      {row.avg_reach.toFixed(1)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="overflow-x-auto rounded-xl shadow-xs-xl shadow-xs border border-border bg-card">
            <div className="border-b border-border px-4 py-3 text-sm font-semibold text-foreground">
              Best Posting Hours (Local Time)
            </div>
            <table className="w-full border-collapse text-left text-sm">
              <thead>
                <tr className="border-b border-border text-xs text-muted-foreground">
                  <th className="px-4 py-2.5">Hour</th>
                  <th className="px-3 py-2.5 text-right">Posts</th>
                  <th className="px-3 py-2.5 text-right">Total Plays</th>
                  <th className="px-4 py-2.5 text-right">Avg Reach</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {data.reach.by_hour.map((row) => (
                  <tr key={row.hour}>
                    <td className="px-4 py-2.5 font-mono text-xs text-foreground">
                      {String(row.hour).padStart(2, "0")}:00
                    </td>
                    <td className="px-3 py-2.5 text-right font-mono tabular-nums text-muted-foreground">
                      {row.posts}
                    </td>
                    <td className="px-3 py-2.5 text-right font-mono tabular-nums text-foreground/85">
                      {row.total_plays}
                    </td>
                    <td className="px-4 py-2.5 text-right font-mono tabular-nums text-primary">
                      {row.avg_reach.toFixed(1)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* A/B Hook Variant Leaderboard (same ingested source, different hooks) */}
      {data?.reach && (data.reach.by_variant?.length ?? 0) > 0 && (
        <div className="overflow-x-auto rounded-xl shadow-xs-xl shadow-xs border border-border bg-card">
          <div className="border-b border-border px-4 py-3 text-sm font-semibold text-foreground">
            A/B Hook Variant Performance
          </div>
          <table className="w-full border-collapse text-left text-sm">
            <thead>
              <tr className="border-b border-border text-xs text-muted-foreground">
                <th className="px-4 py-2.5">Sources</th>
                <th className="px-3 py-2.5">Hook</th>
                <th className="px-3 py-2.5 text-right">Posts</th>
                <th className="px-3 py-2.5 text-right">Plays</th>
                <th className="px-3 py-2.5 text-right">Avg Reach</th>
                <th className="px-3 py-2.5 text-right">Likes</th>
                <th className="px-3 py-2.5 text-right">Comments</th>
                <th className="px-4 py-2.5 text-right">Shares</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {data.reach.by_variant!.map((row, idx) => (
                <tr key={`${row.ingest_group}-${idx}`} className="hover:bg-secondary/50">
                  <td className="px-4 py-2.5 font-mono text-xs text-muted-foreground">
                    #{row.ingest_group}
                  </td>
                  <td className="max-w-[300px] px-3 py-2.5 text-xs text-foreground">
                    {row.hook_variant || "—"}
                  </td>
                  <td className="px-3 py-2.5 text-right font-mono tabular-nums text-muted-foreground">
                    {row.posts}
                  </td>
                  <td className="px-3 py-2.5 text-right font-mono tabular-nums text-foreground/85">
                    {row.total_plays}
                  </td>
                  <td className="px-3 py-2.5 text-right font-mono tabular-nums text-primary">
                    {row.avg_reach.toFixed(1)}
                  </td>
                  <td className="px-3 py-2.5 text-right font-mono tabular-nums text-muted-foreground">
                    {row.total_likes}
                  </td>
                  <td className="px-3 py-2.5 text-right font-mono tabular-nums text-muted-foreground">
                    {row.total_comments}
                  </td>
                  <td className="px-4 py-2.5 text-right font-mono tabular-nums text-[var(--status-ok-text)]">
                    {row.total_shares}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {!data || data.top_hooks.length === 0 ? (
        <div className="rounded-xl shadow-xs-xl shadow-xs border border-border bg-card p-8 text-center text-sm text-muted-foreground">
          No word candidates mined yet. Run <strong>Scrape &amp; Rank</strong> or ingest a <strong>Video Link</strong> from the Queue view.
        </div>
      ) : (
        <div
          tabIndex={0}
          role="region"
          aria-label="Top hook candidates"
          className="overflow-x-auto rounded-xl shadow-xs-xl shadow-xs border border-border bg-card"
        >
          <table className="w-full border-collapse text-left text-sm">
            <thead>
              <tr className="border-b border-border text-xs font-medium text-muted-foreground">
                <th className="px-4 py-3">Phrase</th>
                <th className="px-3 py-3 text-right">N-Gram</th>
                <th className="px-3 py-3 text-right">Frequency</th>
                <th className="px-3 py-3 text-right">Hook Strength</th>
                <th className="px-4 py-3 text-right">Docs</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {data.top_hooks.map((row) => (
                <tr key={`${row.phrase}-${row.ngram_size}`} className="hover:bg-secondary/50">
                  <td className="px-4 py-2.5 font-medium text-foreground">{row.phrase}</td>
                  <td className="px-3 py-2.5 text-right font-mono tabular-nums text-muted-foreground">
                    {row.ngram_size}
                  </td>
                  <td className="px-3 py-2.5 text-right font-mono tabular-nums text-foreground/85">
                    {row.total_freq}
                  </td>
                  <td className="px-3 py-2.5 text-right font-mono tabular-nums text-primary">
                    {row.avg_hook_strength.toFixed(1)}
                  </td>
                  <td className="px-4 py-2.5 text-right font-mono tabular-nums text-muted-foreground">
                    {row.occurrences}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
