import {
  AlertTriangle,
  CheckCircle2,
  GitBranch,
  ShieldAlert,
  ShieldCheck,
} from "lucide-react";
import type {
  EntryRelationship,
  ResearchFinding,
  UnresolvedSignal,
} from "../types";

interface ContradictionExplorerProps {
  findings: ResearchFinding[];
  contradictingRelationships: EntryRelationship[];
  unresolvedSignals: UnresolvedSignal[];
  isFallback?: boolean;
}

function displayDocName(name: string | null | undefined): string {
  if (!name) return "Not specified";
  return name.replace(/^[0-9a-f]{32}_/i, "");
}

function ClaimCard({
  label,
  entryId,
  entry,
  accentClass,
  isFallback,
}: {
  label: string;
  entryId: string;
  entry: ResearchFinding | null;
  accentClass: string;
  isFallback?: boolean;
}) {
  if (!entry) {
    return (
      <div className={`rounded-xl border border-[#2A3850] border-l-4 ${accentClass} bg-[#111827] p-4`}>
        <div className="mb-2 flex items-center gap-2">
          <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-300">
            {label}
          </span>
          <span className="rounded bg-slate-800 px-1.5 py-0.5 font-mono text-[11px] text-slate-300">
            {entryId}
          </span>
        </div>
        <p className="text-xs text-slate-400">
          Entry details are not available in the current findings list.
        </p>
      </div>
    );
  }

  const isVerified = entry.verified === true;
  const isDisputed = entry.status === "disputed";
  const confidencePct =
    entry.confidence !== null ? Math.round(entry.confidence * 100) : null;

  return (
    <div className={`flex flex-col rounded-xl border border-[#2A3850] border-l-4 ${accentClass} bg-[#111827] p-4`}>
      <div className="mb-2.5 flex flex-wrap items-center gap-2">
        <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-200">
          {label}
        </span>
        <span className="rounded bg-slate-800 px-1.5 py-0.5 font-mono text-[11px] text-slate-300">
          {entry.id}
        </span>
        <span
          className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[11px] font-medium ${
            isVerified
              ? "border-emerald-500/30 bg-emerald-500/15 text-emerald-300"
              : "border-amber-500/30 bg-amber-500/15 text-amber-300"
          }`}
        >
          {isVerified ? (
            <ShieldCheck className="h-3 w-3" />
          ) : (
            <ShieldAlert className="h-3 w-3" />
          )}
          {isVerified ? "Verified" : "Unverified"}
        </span>
        {isDisputed && (
          <span className="rounded-full border border-orange-500/40 bg-orange-500/15 px-2 py-0.5 text-[11px] font-medium text-orange-300">
            Disputed
          </span>
        )}
      </div>

      <p className="flex-1 text-sm leading-relaxed text-slate-100">{entry.content}</p>

      <div className="mt-3 space-y-2 border-t border-[#2A3850] pt-3">
        <div className="flex items-center justify-between text-[11px] text-slate-300">
          <span>
            {isFallback
              ? "Confidence: Not scored"
              : confidencePct === null
                ? "Confidence: N/A"
                : `Model-reported confidence: ${confidencePct}%`}
          </span>
        </div>
        {!isFallback && confidencePct !== null && (
          <div className="h-1.5 w-full overflow-hidden rounded-full bg-slate-800">
            <div
              className={`h-full rounded-full ${isVerified ? "bg-emerald-500" : "bg-amber-500"}`}
              style={{ width: `${Math.max(0, Math.min(100, confidencePct))}%` }}
            />
          </div>
        )}

        {entry.source ? (
          <div className="pt-1 text-[11px] text-slate-300">
            <p className="flex flex-wrap items-center gap-x-2 gap-y-1">
              <span>
                <span className="text-slate-400">Document:</span>{" "}
                <span className="font-medium text-slate-100">
                  {displayDocName(entry.source.document)}
                </span>
                {entry.source.section && (
                  <>
                    <span className="mx-1.5 text-slate-500">·</span>
                    <span className="text-slate-400">Section:</span>{" "}
                    <span className="text-slate-200">{entry.source.section}</span>
                  </>
                )}
                {typeof entry.source.page === "number" &&
                  Number.isInteger(entry.source.page) &&
                  entry.source.page > 0 && (
                    <>
                      <span className="mx-1.5 text-slate-500">·</span>
                      <span className="text-slate-200">Page {entry.source.page}</span>
                    </>
                  )}
              </span>
              {entry.source.source_match && (
                <span
                  className={`inline-flex rounded-full border px-2 py-0.5 text-[10px] font-medium ${
                    entry.source.source_match === "matched"
                      ? "border-sky-500/30 bg-sky-500/10 text-sky-300"
                      : entry.source.source_match === "unmatched"
                        ? "border-amber-500/30 bg-amber-500/10 text-amber-300"
                        : "border-slate-600 bg-slate-800/70 text-slate-300"
                  }`}
                >
                  {entry.source.source_match === "matched"
                    ? "Quote found in source"
                    : entry.source.source_match === "unmatched"
                      ? "Quote not found in source"
                      : "No quote provided"}
                </span>
              )}
            </p>
            {entry.source.evidence && (
              <blockquote className="mt-1.5 rounded-lg border border-[#2A3850] bg-[#182235] px-2.5 py-1.5 italic text-slate-200">
                “{entry.source.evidence}”
              </blockquote>
            )}
          </div>
        ) : (
          <p className="pt-1 text-[11px] text-slate-400">
            No source provenance attached to this entry.
          </p>
        )}
      </div>
    </div>
  );
}

export default function ContradictionExplorer({
  findings,
  contradictingRelationships,
  unresolvedSignals,
  isFallback,
}: ContradictionExplorerProps) {
  const findingsById = new Map(findings.map((f) => [f.id, f]));

  return (
    <section className="rounded-2xl border border-[#2A3850] bg-[#182235] p-6">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
        <div>
          <h3 className="flex items-center gap-2 text-sm font-semibold text-white">
            <GitBranch className="h-4 w-4 text-rose-400" />
            Contradiction Explorer ({contradictingRelationships.length})
          </h3>
          <p className="mt-0.5 text-xs text-slate-300">
            Side-by-side comparison of conflicting claims resolved from blackboard relationships
          </p>
        </div>
      </div>

      {contradictingRelationships.length === 0 ? (
        <div className="flex flex-col items-center justify-center rounded-xl border border-dashed border-[#2A3850] bg-[#111827] px-6 py-8 text-center">
          <CheckCircle2 className="mb-2 h-6 w-6 text-emerald-400/80" />
          <p className="text-sm font-medium text-slate-200">No contradictions detected</p>
          <p className="mt-1 text-xs text-slate-400">
            The current research run did not report any contradicting entry relationships.
          </p>
        </div>
      ) : (
        <div className="space-y-4">
          {contradictingRelationships.map((rel, idx) => {
            const claimA = findingsById.get(rel.from_entry_id) ?? null;
            const claimB = findingsById.get(rel.to_entry_id) ?? null;
            const relatedSignals = unresolvedSignals.filter(
              (s) =>
                s.origin_entry === rel.from_entry_id ||
                s.origin_entry === rel.to_entry_id ||
                (claimA?.addresses_signals.includes(s.id) ?? false) ||
                (claimB?.addresses_signals.includes(s.id) ?? false)
            );

            return (
              <div
                key={`${rel.from_entry_id}-${rel.to_entry_id}-${idx}`}
                className="rounded-xl border border-rose-500/25 bg-[#141d2e] p-4"
              >
                <div className="mb-3 flex flex-wrap items-center gap-2 text-xs">
                  <span className="rounded-full border border-rose-500/35 bg-rose-500/15 px-2.5 py-0.5 font-medium text-rose-300">
                    Conflict #{idx + 1}
                  </span>
                  <span className="font-mono text-slate-300">
                    {rel.from_entry_id} contradicts {rel.to_entry_id}
                  </span>
                </div>

                <div className="grid gap-3 md:grid-cols-2">
                  <ClaimCard
                    label="Claim A"
                    entryId={rel.from_entry_id}
                    entry={claimA}
                    accentClass="border-l-rose-500/80"
                    isFallback={isFallback}
                  />
                  <ClaimCard
                    label="Claim B"
                    entryId={rel.to_entry_id}
                    entry={claimB}
                    accentClass="border-l-indigo-500/80"
                    isFallback={isFallback}
                  />
                </div>

                {relatedSignals.length > 0 && (
                  <div className="mt-3 space-y-1.5 border-t border-[#2A3850] pt-3">
                    <p className="flex items-center gap-1.5 text-[11px] font-medium text-pink-300">
                      <AlertTriangle className="h-3.5 w-3.5" />
                      Related Unresolved Signals ({relatedSignals.length})
                    </p>
                    <ul className="space-y-1">
                      {relatedSignals.map((sig) => (
                        <li
                          key={sig.id}
                          className="rounded-lg border border-pink-500/25 bg-pink-500/5 px-2.5 py-1.5 text-xs text-slate-200"
                        >
                          <span className="mr-1.5 font-mono text-pink-300">
                            [{sig.priority}] {sig.id}:
                          </span>
                          {sig.content}
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}
    </section>
  );
}
