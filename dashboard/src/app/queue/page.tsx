"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { RefreshCw, Sparkles, Play } from "lucide-react";
import {
  apiFetch,
  type HealthInfo,
  type JobItem,
  type ScriptItem,
  type TopicItem,
} from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";

export default function QueuePage() {
  const [topics, setTopics] = useState<TopicItem[]>([]);
  const [scripts, setScripts] = useState<ScriptItem[]>([]);
  const [jobs, setJobs] = useState<JobItem[]>([]);
  const [health, setHealth] = useState<HealthInfo | null>(null);
  const [loading, setLoading] = useState(true);
  const [busyAction, setBusyAction] = useState<string | null>(null);
  const [notice, setNotice] = useState<string>("");
  const [error, setError] = useState<string>("");

  const loadAll = useCallback(async () => {
    try {
      const [t, s, j, h] = await Promise.all([
        apiFetch<TopicItem[]>("/api/topics"),
        apiFetch<ScriptItem[]>("/api/scripts"),
        apiFetch<JobItem[]>("/api/jobs"),
        apiFetch<HealthInfo>("/api/health"),
      ]);
      setTopics(t);
      setScripts(s);
      setJobs(j);
      setHealth(h);
      setError("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load queue");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    let active = true;
    const sync = () => {
      Promise.all([
        apiFetch<TopicItem[]>("/api/topics"),
        apiFetch<ScriptItem[]>("/api/scripts"),
        apiFetch<JobItem[]>("/api/jobs"),
        apiFetch<HealthInfo>("/api/health"),
      ])
        .then(([t, s, j, h]) => {
          if (!active) return;
          setTopics(t);
          setScripts(s);
          setJobs(j);
          setHealth(h);
          setError("");
        })
        .catch((err) => {
          if (active) {
            setError(err instanceof Error ? err.message : "Failed to load queue");
          }
        })
        .finally(() => {
          if (active) setLoading(false);
        });
    };
    sync();
    const timer = setInterval(sync, 5000);
    return () => {
      active = false;
      clearInterval(timer);
    };
  }, []);

  async function handleScrape() {
    setBusyAction("scrape");
    setNotice("");
    try {
      const res = await apiFetch<{ job_id?: number }>("/api/topics/scrape", {
        method: "POST",
      });
      setNotice(`Scrape & rank job #${res.job_id ?? "done"} queued.`);
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Scrape failed");
    } finally {
      setBusyAction(null);
    }
  }

  async function handleGenerate(language: "bn" | "en", topicId?: number) {
    setBusyAction(topicId ? `topic-${topicId}` : `gen-${language}`);
    setNotice("");
    try {
      const res = await apiFetch<{ job_id?: number }>("/api/scripts/generate", {
        method: "POST",
        body: JSON.stringify({
          topic_id: topicId ?? null,
          language,
          auto_render: true,
        }),
      });
      setNotice(
        `Queued ${language.toUpperCase()} script + render pipeline (Job #${res.job_id ?? "—"}).`
      );
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Generation failed");
    } finally {
      setBusyAction(null);
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-4 border-b border-[#1E293B] pb-5 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-[22px] font-semibold tracking-tight text-[#F8FAFC]">
            Production Queue
          </h1>
          <p className="mt-1 text-sm text-[#94A3B8]">
            Scraped tech signals, ranked topics, and generated Bangla / English reel scripts.
          </p>
        </div>

        <div className="flex flex-wrap gap-2">
          <Button
            type="button"
            variant="outline"
            onClick={handleScrape}
            disabled={busyAction !== null}
            className="min-h-[44px] border-[#334155] bg-[#101624] text-[#F8FAFC] hover:bg-[#161F33]"
          >
            <RefreshCw className={`mr-2 h-4 w-4 ${busyAction === "scrape" ? "animate-spin" : ""}`} />
            Scrape &amp; Rank
          </Button>
          <Button
            type="button"
            onClick={() => handleGenerate("bn")}
            disabled={busyAction !== null}
            className="min-h-[44px] bg-[#06B6D4] font-semibold text-[#041016] hover:bg-[#22D3EE]"
          >
            <Sparkles className="mr-2 h-4 w-4" />
            Auto Reel (BN)
          </Button>
          <Button
            type="button"
            variant="secondary"
            onClick={() => handleGenerate("en")}
            disabled={busyAction !== null}
            className="min-h-[44px] bg-[#161F33] text-[#F8FAFC] hover:bg-[#1E293B]"
          >
            <Play className="mr-2 h-4 w-4" />
            Auto Reel (EN)
          </Button>
        </div>
      </div>

      {/* Type-first KPI strip */}
      <section aria-label="Pipeline metrics" className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <div className="rounded-md border border-[#1E293B] bg-[#101624] px-4 py-3">
          <div className="text-xs font-medium text-[#94A3B8]">Topics</div>
          <div className="mt-1 font-mono text-2xl font-semibold tabular-nums text-[#F8FAFC]">
            {health?.counts?.topics ?? 0}
          </div>
        </div>
        <div className="rounded-md border border-[#1E293B] bg-[#101624] px-4 py-3">
          <div className="text-xs font-medium text-[#94A3B8]">Scripts</div>
          <div className="mt-1 font-mono text-2xl font-semibold tabular-nums text-[#F8FAFC]">
            {health?.counts?.scripts ?? 0}
          </div>
        </div>
        <div className="rounded-md border border-[#1E293B] bg-[#101624] px-4 py-3">
          <div className="text-xs font-medium text-[#94A3B8]">Renders</div>
          <div className="mt-1 font-mono text-2xl font-semibold tabular-nums text-[#06B6D4]">
            {health?.counts?.renders ?? 0}
          </div>
        </div>
        <div className="rounded-md border border-[#1E293B] bg-[#101624] px-4 py-3">
          <div className="text-xs font-medium text-[#94A3B8]">DuckDB Hooks</div>
          <div className="mt-1 font-mono text-2xl font-semibold tabular-nums text-[#F8FAFC]">
            {health?.analytics?.word_candidates ?? 0}
          </div>
        </div>
      </section>

      {notice && (
        <div role="status" className="rounded-md border border-[#06B6D4]/40 bg-[#06B6D4]/10 px-4 py-2.5 text-sm text-[#67E8F9]">
          {notice}
        </div>
      )}
      {error && (
        <div role="alert" className="rounded-md border border-[#EF4444]/40 bg-[#EF4444]/10 px-4 py-2.5 text-sm text-[#FCA5A5]">
          {error}
        </div>
      )}

      <Tabs defaultValue="scripts" className="space-y-4">
        <TabsList className="bg-[#101624] border border-[#1E293B]">
          <TabsTrigger value="scripts">Scripts ({scripts.length})</TabsTrigger>
          <TabsTrigger value="topics">Topics ({topics.length})</TabsTrigger>
          <TabsTrigger value="jobs">Worker Jobs ({jobs.length})</TabsTrigger>
        </TabsList>

        <TabsContent value="scripts">
          {loading ? (
            <div className="rounded-md border border-[#1E293B] bg-[#101624] p-8 text-center text-sm text-[#94A3B8]">
              Loading scripts…
            </div>
          ) : scripts.length === 0 ? (
            <div className="rounded-md border border-[#1E293B] bg-[#101624] p-8 text-center text-sm text-[#94A3B8]">
              No scripts generated yet. Scrape topics or click <strong>Auto Reel (BN)</strong> to start.
            </div>
          ) : (
            <div className="divide-y divide-[#1E293B] rounded-md border border-[#1E293B] bg-[#101624]">
              {scripts.map((s) => (
                <div
                  key={s.id}
                  className="flex flex-col gap-3 p-4 sm:flex-row sm:items-center sm:justify-between"
                >
                  <div className="min-w-0 space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <Badge variant="outline" className="border-[#334155] font-mono text-[11px] uppercase text-[#06B6D4]">
                        {s.language}
                      </Badge>
                      <Badge
                        variant="outline"
                        className={`font-mono text-[11px] uppercase ${
                          s.status === "rendered" || s.status === "approved"
                            ? "border-[#10B981]/40 text-[#10B981]"
                            : s.status === "rejected"
                            ? "border-[#EF4444]/40 text-[#EF4444]"
                            : "border-[#F59E0B]/40 text-[#F59E0B]"
                        }`}
                      >
                        {s.status}
                      </Badge>
                      <span className="font-mono text-xs text-[#64748B]">
                        {s.scene_count} scenes
                      </span>
                    </div>
                    <h2 className="truncate text-sm font-semibold text-[#F8FAFC]">
                      {s.title}
                    </h2>
                    <p className="line-clamp-1 text-xs text-[#94A3B8]">{s.hook}</p>
                  </div>

                  <div className="flex shrink-0 items-center gap-2">
                    <Link
                      href={`/studio/${s.id}`}
                      className="inline-flex min-h-[44px] items-center justify-center rounded-md border border-[#334155] bg-[#161F33] px-4 text-xs font-semibold text-[#F8FAFC] hover:bg-[#1E293B]"
                    >
                      Open Studio →
                    </Link>
                  </div>
                </div>
              ))}
            </div>
          )}
        </TabsContent>

        <TabsContent value="topics">
          {topics.length === 0 ? (
            <div className="rounded-md border border-[#1E293B] bg-[#101624] p-8 text-center text-sm text-[#94A3B8]">
              No topics scraped yet. Click <strong>Scrape &amp; Rank</strong> above.
            </div>
          ) : (
            <div
              tabIndex={0}
              role="region"
              aria-label="Scraped tech topics"
              className="overflow-x-auto rounded-md border border-[#1E293B] bg-[#101624]"
            >
              <table className="w-full border-collapse text-left text-sm">
                <thead>
                  <tr className="border-b border-[#1E293B] text-xs font-medium text-[#94A3B8]">
                    <th className="px-4 py-3">Topic</th>
                    <th className="px-3 py-3">Source</th>
                    <th className="px-3 py-3 text-right">Viral</th>
                    <th className="px-3 py-3 text-right">Risk</th>
                    <th className="px-4 py-3 text-right">Action</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#1E293B]">
                  {topics.map((t) => (
                    <tr key={t.id} className="hover:bg-[#161F33]/50">
                      <td className="max-w-md px-4 py-3">
                        <div className="font-medium text-[#F8FAFC]">{t.title}</div>
                        <div className="mt-0.5 line-clamp-1 text-xs text-[#94A3B8]">
                          {t.recommended_angle || t.url}
                        </div>
                      </td>
                      <td className="px-3 py-3 font-mono text-xs text-[#94A3B8]">{t.source}</td>
                      <td className="px-3 py-3 text-right font-mono tabular-nums text-[#10B981]">
                        {t.viral_score.toFixed(0)}
                      </td>
                      <td className="px-3 py-3 text-right font-mono tabular-nums text-[#F59E0B]">
                        {t.copyright_risk.toFixed(0)}
                      </td>
                      <td className="px-4 py-3 text-right">
                        <Button
                          type="button"
                          size="sm"
                          variant="outline"
                          disabled={busyAction !== null}
                          onClick={() => handleGenerate("bn", t.id)}
                          className="min-h-[36px] border-[#334155] bg-[#161F33] text-xs text-[#F8FAFC]"
                        >
                          Script This
                        </Button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </TabsContent>

        <TabsContent value="jobs">
          <div className="divide-y divide-[#1E293B] rounded-md border border-[#1E293B] bg-[#101624]">
            {jobs.length === 0 ? (
              <div className="p-8 text-center text-sm text-[#94A3B8]">No background jobs recorded.</div>
            ) : (
              jobs.map((job) => (
                <div key={job.id} className="p-4 space-y-2">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2 font-mono text-xs">
                      <span className="text-[#F8FAFC]">#{job.id}</span>
                      <span className="text-[#06B6D4]">{job.job_type}</span>
                    </div>
                    <Badge
                      variant="outline"
                      className={`font-mono text-[11px] uppercase ${
                        job.status === "completed"
                          ? "border-[#10B981]/40 text-[#10B981]"
                          : job.status === "failed"
                          ? "border-[#EF4444]/40 text-[#EF4444]"
                          : "border-[#F59E0B]/40 text-[#F59E0B]"
                      }`}
                    >
                      {job.status}
                    </Badge>
                  </div>
                  {job.logs && (
                    <pre className="overflow-x-auto rounded bg-[#090D16] p-2.5 font-mono text-[11px] text-[#94A3B8]">
                      {job.logs}
                    </pre>
                  )}
                </div>
              ))
            )}
          </div>
        </TabsContent>
      </Tabs>
    </div>
  );
}
