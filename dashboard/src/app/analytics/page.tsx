"use client";

import React, { useEffect, useState } from "react";
import { apiFetch, type AnalyticsResponse } from "@/lib/api";

export default function AnalyticsPage() {
  const [data, setData] = useState<AnalyticsResponse | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    apiFetch<AnalyticsResponse>("/api/analytics")
      .then(setData)
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load DuckDB analytics"));
  }, []);

  return (
    <div className="space-y-6">
      <div className="border-b border-[#1E293B] pb-5">
        <h1 className="text-[22px] font-semibold tracking-tight text-[#F8FAFC]">
          DuckDB Hook &amp; Word Candidates
        </h1>
        <p className="mt-1 text-sm text-[#94A3B8]">
          Vectorized n-gram hook strength mining across scraped tech feeds and YouTube transcripts.
        </p>
      </div>

      {error && (
        <div role="alert" className="rounded-md border border-[#EF4444]/40 bg-[#EF4444]/10 px-4 py-2.5 text-sm text-[#FCA5A5]">
          {error}
        </div>
      )}

      <div className="grid grid-cols-2 gap-3 sm:max-w-md">
        <div className="rounded-md border border-[#1E293B] bg-[#101624] px-4 py-3">
          <div className="text-xs text-[#94A3B8]">Subtitle Corpus</div>
          <div className="mt-1 font-mono text-2xl font-semibold tabular-nums text-[#F8FAFC]">
            {data?.corpus?.subtitles ?? 0}
          </div>
        </div>
        <div className="rounded-md border border-[#1E293B] bg-[#101624] px-4 py-3">
          <div className="text-xs text-[#94A3B8]">Word Candidates</div>
          <div className="mt-1 font-mono text-2xl font-semibold tabular-nums text-[#06B6D4]">
            {data?.corpus?.word_candidates ?? 0}
          </div>
        </div>
      </div>

      {!data || data.top_hooks.length === 0 ? (
        <div className="rounded-md border border-[#1E293B] bg-[#101624] p-8 text-center text-sm text-[#94A3B8]">
          No word candidates mined yet. Run <strong>Scrape &amp; Rank</strong> from the Queue view.
        </div>
      ) : (
        <div
          tabIndex={0}
          role="region"
          aria-label="Top hook candidates"
          className="overflow-x-auto rounded-md border border-[#1E293B] bg-[#101624]"
        >
          <table className="w-full border-collapse text-left text-sm">
            <thead>
              <tr className="border-b border-[#1E293B] text-xs font-medium text-[#94A3B8]">
                <th className="px-4 py-3">Phrase</th>
                <th className="px-3 py-3 text-right">N-Gram</th>
                <th className="px-3 py-3 text-right">Frequency</th>
                <th className="px-3 py-3 text-right">Hook Strength</th>
                <th className="px-4 py-3 text-right">Docs</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#1E293B]">
              {data.top_hooks.map((row) => (
                <tr key={`${row.phrase}-${row.ngram_size}`} className="hover:bg-[#161F33]/50">
                  <td className="px-4 py-2.5 font-medium text-[#F8FAFC]">{row.phrase}</td>
                  <td className="px-3 py-2.5 text-right font-mono tabular-nums text-[#94A3B8]">
                    {row.ngram_size}
                  </td>
                  <td className="px-3 py-2.5 text-right font-mono tabular-nums text-[#CBD5E1]">
                    {row.total_freq}
                  </td>
                  <td className="px-3 py-2.5 text-right font-mono tabular-nums text-[#06B6D4]">
                    {row.avg_hook_strength.toFixed(1)}
                  </td>
                  <td className="px-4 py-2.5 text-right font-mono tabular-nums text-[#94A3B8]">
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
