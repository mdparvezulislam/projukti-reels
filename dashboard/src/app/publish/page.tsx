"use client";

import React, { Suspense, useCallback, useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import { Calendar, Send } from "lucide-react";
import {
  apiFetch,
  type PublicationItem,
  type RenderItem,
} from "@/lib/api";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";

function PublishWorkspace() {
  const searchParams = useSearchParams();
  const initialRenderId = Number(searchParams.get("render_id") || 0);

  const [renders, setRenders] = useState<RenderItem[]>([]);
  const [pubs, setPubs] = useState<PublicationItem[]>([]);
  const [selectedRenderId, setSelectedRenderId] = useState<number>(initialRenderId);
  const [ytChecked, setYtChecked] = useState(true);
  const [fbChecked, setFbChecked] = useState(true);
  const [mode, setMode] = useState<"sandbox" | "live">("sandbox");
  const [scheduledFor, setScheduledFor] = useState("");
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    try {
      const [r, p] = await Promise.all([
        apiFetch<RenderItem[]>("/api/renders"),
        apiFetch<PublicationItem[]>("/api/publish"),
      ]);
      const passed = r.filter((x) => x.qc_passed === 1);
      setRenders(passed);
      if (!selectedRenderId && passed.length > 0) {
        setSelectedRenderId(passed[0].id);
      }
      setPubs(p);
      setError("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load publish data");
    }
  }, [selectedRenderId]);

  useEffect(() => {
    let active = true;
    Promise.all([
      apiFetch<RenderItem[]>("/api/renders"),
      apiFetch<PublicationItem[]>("/api/publish"),
    ])
      .then(([r, p]) => {
        if (!active) return;
        const passed = r.filter((x) => x.qc_passed === 1);
        setRenders(passed);
        setSelectedRenderId((prev) => (prev || (passed.length > 0 ? passed[0].id : 0)));
        setPubs(p);
        setError("");
      })
      .catch((err) => {
        if (active) {
          setError(err instanceof Error ? err.message : "Failed to load publish data");
        }
      });
    return () => {
      active = false;
    };
  }, []);

  async function handlePublish(e: React.FormEvent) {
    e.preventDefault();
    const platforms: Array<"youtube" | "facebook"> = [];
    if (ytChecked) platforms.push("youtube");
    if (fbChecked) platforms.push("facebook");
    if (!selectedRenderId || platforms.length === 0) {
      setError("Select a QC-passed render and at least one platform.");
      return;
    }
    setBusy(true);
    setNotice("");
    setError("");
    try {
      const res = await apiFetch<{ results: Array<{ platform: string; status: string }> }>(
        "/api/publish",
        {
          method: "POST",
          body: JSON.stringify({
            render_id: selectedRenderId,
            platforms,
            mode,
            scheduled_for: scheduledFor ? new Date(scheduledFor).toISOString() : null,
          }),
        }
      );
      setNotice(
        `Processed ${res.results.map((x) => `${x.platform}: ${x.status}`).join(", ")}`
      );
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Publish failed");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-6">
      <div className="border-b border-[#1E293B] pb-5">
        <h1 className="text-[22px] font-semibold tracking-tight text-[#F8FAFC]">
          Publish &amp; Schedule
        </h1>
        <p className="mt-1 text-sm text-[#94A3B8]">
          YouTube Shorts (Data API v3) and Facebook Page Reels (Graph API v27.0) with Sandbox guard.
        </p>
      </div>

      <form
        onSubmit={handlePublish}
        className="space-y-4 rounded-md border border-[#1E293B] bg-[#101624] p-5"
      >
        <div className="grid gap-4 md:grid-cols-2">
          <div className="space-y-1.5">
            <Label htmlFor="render-select">QC-Passed Reel</Label>
            <select
              id="render-select"
              value={selectedRenderId || ""}
              onChange={(e) => setSelectedRenderId(Number(e.target.value))}
              className="h-11 w-full rounded-md border border-[#1E293B] bg-[#090D16] px-3 text-sm text-[#F8FAFC]"
            >
              {renders.length === 0 ? (
                <option value="">No QC-passed renders yet</option>
              ) : (
                renders.map((r) => (
                  <option key={r.id} value={r.id}>
                    #{r.id} — {r.script_title || `Script #${r.script_id}`} ({r.duration_sec.toFixed(1)}s)
                  </option>
                ))
              )}
            </select>
          </div>

          <div className="space-y-1.5">
            <Label htmlFor="publish-mode">Execution Mode</Label>
            <select
              id="publish-mode"
              value={mode}
              onChange={(e) => setMode(e.target.value === "live" ? "live" : "sandbox")}
              className="h-11 w-full rounded-md border border-[#1E293B] bg-[#090D16] px-3 text-sm text-[#F8FAFC]"
            >
              <option value="sandbox">Safe Sandbox (Dry-Run Simulation)</option>
              <option value="live">Live API Upload (Requires Tokens)</option>
            </select>
          </div>
        </div>

        <div className="grid gap-4 md:grid-cols-2">
          <fieldset className="space-y-2 rounded border border-[#1E293B] bg-[#090D16] p-3">
            <legend className="px-1 text-xs font-medium text-[#94A3B8]">Target Platforms</legend>
            <div className="flex flex-wrap gap-5 pt-1">
              <label className="inline-flex min-h-[36px] items-center gap-2 text-sm cursor-pointer">
                <input
                  type="checkbox"
                  checked={ytChecked}
                  onChange={(e) => setYtChecked(e.target.checked)}
                  className="h-4 w-4 accent-[#06B6D4]"
                />
                YouTube Shorts
              </label>
              <label className="inline-flex min-h-[36px] items-center gap-2 text-sm cursor-pointer">
                <input
                  type="checkbox"
                  checked={fbChecked}
                  onChange={(e) => setFbChecked(e.target.checked)}
                  className="h-4 w-4 accent-[#06B6D4]"
                />
                Facebook Page Reels
              </label>
            </div>
          </fieldset>

          <div className="space-y-1.5">
            <Label htmlFor="sched-dt">Schedule (Optional — blank publishes immediately)</Label>
            <Input
              id="sched-dt"
              type="datetime-local"
              value={scheduledFor}
              onChange={(e) => setScheduledFor(e.target.value)}
              className="h-11 bg-[#090D16] border-[#1E293B] font-mono text-sm"
            />
          </div>
        </div>

        {notice && (
          <div role="status" className="rounded-md border border-[#10B981]/40 bg-[#10B981]/10 px-4 py-2.5 text-sm text-[#34D399]">
            {notice}
          </div>
        )}
        {error && (
          <div role="alert" className="rounded-md border border-[#EF4444]/40 bg-[#EF4444]/10 px-4 py-2.5 text-sm text-[#FCA5A5]">
            {error}
          </div>
        )}

        <Button
          type="submit"
          disabled={busy || renders.length === 0}
          className="min-h-[44px] bg-[#06B6D4] font-semibold text-[#041016] hover:bg-[#22D3EE]"
        >
          {scheduledFor ? (
            <>
              <Calendar className="mr-2 h-4 w-4" /> Schedule Reel
            </>
          ) : (
            <>
              <Send className="mr-2 h-4 w-4" /> Publish Reel ({mode.toUpperCase()})
            </>
          )}
        </Button>
      </form>

      <section aria-label="Publication history">
        <h2 className="mb-3 text-sm font-semibold text-[#F8FAFC]">Publication Ledger</h2>
        {pubs.length === 0 ? (
          <div className="rounded-md border border-[#1E293B] bg-[#101624] p-8 text-center text-sm text-[#94A3B8]">
            No publications recorded yet.
          </div>
        ) : (
          <div
            tabIndex={0}
            role="region"
            aria-label="Publication history table"
            className="overflow-x-auto rounded-md border border-[#1E293B] bg-[#101624]"
          >
            <table className="w-full border-collapse text-left text-sm">
              <thead>
                <tr className="border-b border-[#1E293B] text-xs font-medium text-[#94A3B8]">
                  <th className="px-4 py-3">Reel</th>
                  <th className="px-3 py-3">Platform</th>
                  <th className="px-3 py-3">Mode</th>
                  <th className="px-3 py-3">Status</th>
                  <th className="px-4 py-3">URL / Note</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#1E293B]">
                {pubs.map((p) => (
                  <tr key={p.id}>
                    <td className="px-4 py-3 font-medium text-[#F8FAFC]">
                      {p.script_title || `Render #${p.render_id}`}
                    </td>
                    <td className="px-3 py-3 font-mono text-xs uppercase text-[#CBD5E1]">
                      {p.platform}
                    </td>
                    <td className="px-3 py-3">
                      <Badge variant="outline" className="font-mono text-[11px] uppercase">
                        {p.mode}
                      </Badge>
                    </td>
                    <td className="px-3 py-3 font-mono text-xs text-[#10B981]">
                      {p.status}
                    </td>
                    <td className="px-4 py-3 font-mono text-xs text-[#94A3B8]">
                      {p.error_message || p.url || p.scheduled_for || "—"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}

export default function PublishPage() {
  return (
    <Suspense fallback={<div className="p-8 text-sm text-[#94A3B8]">Loading publish workspace…</div>}>
      <PublishWorkspace />
    </Suspense>
  );
}
