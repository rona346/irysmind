import { useEffect, useRef, useState, type FormEvent } from "react";
import {
  Activity,
  AlertTriangle,
  ArrowRight,
  Brain,
  CheckCircle2,
  Clock,
  FileBarChart2,
  FileSearch,
  FileText,
  GitBranch,
  History,
  Layers,
  Loader2,
  LogOut,
  Plus,
  Printer,
  Search,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  Upload,
  XCircle,
} from "lucide-react";
import {
  cancelResearch,
  createSession,
  getSession,
  getSessionResult,
  getSessionRun,
  listSessionRuns,
  listSessions,
  runResearch,
  setAuthTokenProvider,
  setUnauthorizedHandler,
  uploadDocuments,
  type SessionListItem,
  type SessionRunSummary,
} from "./api";
import type { User } from "firebase/auth";
import AuthGate from "./components/AuthGate";
import ContradictionExplorer from "./components/ContradictionExplorer";
import {
  getFirebaseIdToken,
  isFirebaseConfigured,
  logoutFirebase,
  subscribeAuthState,
} from "./firebase";
import type {
  DocumentUploadItem,
  EntryCategory,
  ResearchFinding,
  ResearchRunResponse,
  SessionResponse,
} from "./types";

type NavTab = "research" | "documents" | "history" | "reports";
type AgentState = "idle" | "running" | "cancelling" | "cancelled" | "completed" | "failed";

const ACTIVE_SESSION_KEY = "irysmind_active_session_id";
const SELECTED_RUN_KEY = "irysmind_selected_run_id";

function displayDocName(name: string | null | undefined): string {
  if (!name) return "unknown";
  return name.replace(/^[0-9a-f]{32}_/i, "");
}

function isPlaceholderSummary(text: string): boolean {
  return text.trim().toLowerCase() === "concise executive summary";
}

const CATEGORY_META: Record<
  EntryCategory,
  { label: string; badge: string; border: string }
> = {
  verified_evidence: {
    label: "Verified Evidence",
    badge: "bg-emerald-500/15 text-emerald-300 border-emerald-500/30",
    border: "border-l-emerald-500/70",
  },
  unverified_evidence: {
    label: "Unverified Evidence",
    badge: "bg-amber-500/15 text-amber-300 border-amber-500/30",
    border: "border-l-amber-500/70",
  },
  analysis: {
    label: "Analysis",
    badge: "bg-sky-500/15 text-sky-300 border-sky-500/30",
    border: "border-l-sky-500/70",
  },
  strategy: {
    label: "Strategy",
    badge: "bg-indigo-500/15 text-indigo-300 border-indigo-500/30",
    border: "border-l-indigo-500/70",
  },
  gap: {
    label: "Unresolved Gap",
    badge: "bg-rose-500/15 text-rose-300 border-rose-500/30",
    border: "border-l-rose-500/70",
  },
  other: {
    label: "Other",
    badge: "bg-slate-500/15 text-slate-300 border-slate-500/30",
    border: "border-l-slate-500/60",
  },
};

const SWARM_AGENTS = [
  { id: "planner", name: "Planner", role: "Decomposes research task", icon: Brain },
  { id: "researcher", name: "Researcher", role: "Extracts source facts", icon: FileSearch },
  { id: "analyst", name: "Analyst", role: "Cross-references claims", icon: Activity },
  { id: "verifier", name: "Verifier", role: "Checks provenance & conflicts", icon: ShieldCheck },
  { id: "synthesizer", name: "Synthesizer", role: "Produces executive output", icon: Sparkles },
] as const;

const LIGHTWEIGHT_STAGES = [
  { id: "analysis", name: "Lightweight Analysis", role: "Single structured LLM call", icon: Brain },
  { id: "extraction", name: "Evidence Extraction", role: "Sources and claims parsed", icon: FileSearch },
  { id: "relationships", name: "Relationship Detection", role: "Supporting and contradictory relationships mapped", icon: GitBranch },
  { id: "generation", name: "Result Generation", role: "Summary and report generated", icon: Sparkles },
] as const;

function StatusPill({ state }: { state: AgentState }) {
  const styles: Record<AgentState, string> = {
    idle: "border-slate-700 bg-slate-800/80 text-slate-300",
    running: "border-indigo-500/40 bg-indigo-500/15 text-indigo-300",
    cancelling: "border-amber-500/40 bg-amber-500/15 text-amber-300",
    cancelled: "border-slate-600 bg-slate-700/60 text-slate-200",
    completed: "border-emerald-500/40 bg-emerald-500/15 text-emerald-300",
    failed: "border-rose-500/40 bg-rose-500/15 text-rose-300",
  };
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border px-2 py-0.5 text-[11px] font-medium capitalize ${styles[state]}`}
    >
      {(state === "running" || state === "cancelling") && (
        <Loader2 className="h-3 w-3 animate-spin" />
      )}
      {state === "completed" && <CheckCircle2 className="h-3 w-3" />}
      {(state === "failed" || state === "cancelled") && <XCircle className="h-3 w-3" />}
      {state === "idle" && <Clock className="h-3 w-3" />}
      {state}
    </span>
  );
}

function CategoryBadge({ finding }: { finding: ResearchFinding }) {
  const meta = CATEGORY_META[finding.category] ?? CATEGORY_META.other;
  const isVerified = finding.verified === true;
  return (
    <span
      className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-[11px] font-medium ${meta.badge}`}
    >
      {isVerified ? (
        <ShieldCheck className="h-3 w-3" />
      ) : (
        <ShieldAlert className="h-3 w-3" />
      )}
      {meta.label}
    </span>
  );
}

export default function App() {
  const firebaseEnabled = isFirebaseConfigured();
  const [authLoading, setAuthLoading] = useState(firebaseEnabled);
  const [authUser, setAuthUser] = useState<User | null>(null);
  const [activeTab, setActiveTab] = useState<NavTab>("research");
  const [session, setSession] = useState<SessionResponse | null>(null);
  const [uploads, setUploads] = useState<DocumentUploadItem[]>([]);
  const [selectedFiles, setSelectedFiles] = useState<File[]>([]);
  const [question, setQuestion] = useState("");
  const [researchMode, setResearchMode] = useState<"lightweight" | "full">("lightweight");
  const [result, setResult] = useState<ResearchRunResponse | null>(null);
  const [history, setHistory] = useState<SessionRunSummary[]>([]);
  const [savedSessions, setSavedSessions] = useState<SessionListItem[]>([]);
  const [allReports, setAllReports] = useState<SessionRunSummary[]>([]);
  const [selectedReport, setSelectedReport] = useState<{
    meta: SessionRunSummary;
    data: ResearchRunResponse;
  } | null>(null);
  const [reportsLoading, setReportsLoading] = useState(false);
  const [reportsError, setReportsError] = useState<string | null>(null);

  const [creating, setCreating] = useState(false);
  const [restoring, setRestoring] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [running, setRunning] = useState(false);
  const [cancelling, setCancelling] = useState(false);
  const [cancelled, setCancelled] = useState(false);
  const [runFailed, setRunFailed] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const restoreStartedRef = useRef(false);
  const historyLoadSeqRef = useRef(0);
  const abortControllerRef = useRef<AbortController | null>(null);
  const pendingPrintRef = useRef(false);

  async function refreshAllReports(sessionsInput?: SessionListItem[]) {
    setReportsLoading(true);
    setReportsError(null);
    try {
      const sessions = sessionsInput ?? (await listSessions());
      setSavedSessions(sessions);
      const settled = await Promise.allSettled(
        sessions.map((s) => listSessionRuns(s.session_id))
      );
      const combined: SessionRunSummary[] = [];
      for (const r of settled) {
        if (r.status === "fulfilled") {
          combined.push(...r.value);
        }
      }
      combined.sort((a, b) => b.created_at.localeCompare(a.created_at));
      setAllReports(combined);
    } catch (err) {
      setReportsError(
        err instanceof Error ? err.message : "Failed to load saved reports."
      );
    } finally {
      setReportsLoading(false);
    }
  }

  async function openSavedReport(item: SessionRunSummary, shouldPrint: boolean) {
    const seq = ++historyLoadSeqRef.current;
    setError(null);
    setReportsError(null);
    try {
      const loaded = await getSessionRun(item.session_id, item.run_id);
      if (seq !== historyLoadSeqRef.current) return;
      window.localStorage.setItem(ACTIVE_SESSION_KEY, item.session_id);
      window.localStorage.setItem(SELECTED_RUN_KEY, item.run_id);
      setSelectedReport({ meta: item, data: loaded });
      if (shouldPrint) {
        pendingPrintRef.current = true;
      }
      setActiveTab("reports");
    } catch (err) {
      if (seq !== historyLoadSeqRef.current) return;
      setReportsError(
        err instanceof Error ? err.message : "Failed to load saved report."
      );
    }
  }

  useEffect(() => {
    if (pendingPrintRef.current && activeTab === "reports" && selectedReport) {
      pendingPrintRef.current = false;
      const timer = window.setTimeout(() => {
        window.print();
      }, 100);
      return () => window.clearTimeout(timer);
    }
  }, [activeTab, selectedReport]);

  useEffect(() => {
    if (!firebaseEnabled) {
      setAuthTokenProvider(null);
      setUnauthorizedHandler(null);
      setAuthLoading(false);
      return;
    }
    setAuthTokenProvider(getFirebaseIdToken);
    setUnauthorizedHandler(() => {
      logoutFirebase().catch(() => {});
    });
    const unsubscribe = subscribeAuthState((user) => {
      setAuthUser((prev) => {
        if (prev && (!user || prev.uid !== user.uid)) {
          window.localStorage.removeItem(ACTIVE_SESSION_KEY);
          window.localStorage.removeItem(SELECTED_RUN_KEY);
          restoreStartedRef.current = false;
          setSession(null);
          setUploads([]);
          setSelectedFiles([]);
          setQuestion("");
          setResult(null);
          setHistory([]);
          setSavedSessions([]);
          setAllReports([]);
          setSelectedReport(null);
          setError(null);
          setNotice(null);
        }
        return user;
      });
      setAuthLoading(false);
    });
    return () => {
      unsubscribe();
      setAuthTokenProvider(null);
      setUnauthorizedHandler(null);
    };
  }, [firebaseEnabled]);

  useEffect(() => {
    if (firebaseEnabled && (authLoading || !authUser)) return;
    if (restoreStartedRef.current) return;
    restoreStartedRef.current = true;

    listSessions()
      .then((sessions) => {
        setSavedSessions(sessions);
        return refreshAllReports(sessions);
      })
      .catch(() => {
        // Non-fatal: active session restoration proceeds independently.
      });

    const savedId = window.localStorage.getItem(ACTIVE_SESSION_KEY);
    if (!savedId) return;

    setRestoring(true);
    getSession(savedId)
      .then(async (s) => {
        setSession(s);
        setUploads(
          s.documents.map((d) => ({
            session_id: s.session_id,
            document_id: d.document_id,
            filename: d.filename,
            file_type: d.file_type,
            extracted_text_length: d.extracted_text_length,
            ingestion_status: d.ingestion_status,
          }))
        );
        const savedRunId = window.localStorage.getItem(SELECTED_RUN_KEY);
        const [latestResult, savedRuns] = await Promise.all([
          getSessionResult(s.session_id),
          listSessionRuns(s.session_id),
        ]);
        let restoredResult = latestResult;
        if (savedRunId) {
          try {
            restoredResult = await getSessionRun(s.session_id, savedRunId);
          } catch {
            window.localStorage.removeItem(SELECTED_RUN_KEY);
          }
        }
        if (restoredResult) {
          setResult(restoredResult);
          setQuestion(restoredResult.question);
        }
        setHistory(savedRuns);
      })
      .catch((err) => {
        const msg = err instanceof Error ? err.message : "Failed to restore session.";
        if (msg.toLowerCase().includes("session not found") || msg.includes("404")) {
          window.localStorage.removeItem(ACTIVE_SESSION_KEY);
        } else {
          setError(msg);
        }
      })
      .finally(() => {
        setRestoring(false);
      });
  }, [firebaseEnabled, authLoading, authUser]);

  const swarmState: AgentState = cancelling
    ? "cancelling"
    : running
      ? "running"
      : cancelled
        ? "cancelled"
        : runFailed
          ? "failed"
          : result
            ? "completed"
            : "idle";

  async function handleCreateSession() {
    setError(null);
    setNotice(null);
    setRunFailed(false);
    setCreating(true);
    try {
      const s = await createSession();
      window.localStorage.setItem(ACTIVE_SESSION_KEY, s.session_id);
      window.localStorage.removeItem(SELECTED_RUN_KEY);
      setSession(s);
      setUploads([]);
      setResult(null);
      setActiveTab("research");
      listSessions().then(setSavedSessions).catch(() => {});
      setNotice(`Session ${s.session_id.slice(0, 12)}… created.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create session.");
    } finally {
      setCreating(false);
    }
  }

  async function handleUpload(e: FormEvent) {
    e.preventDefault();
    if (!session) {
      setError("Create a research session before uploading documents.");
      return;
    }
    if (selectedFiles.length === 0) {
      setError("Select at least one PDF, DOCX, or XLSX file.");
      return;
    }
    setError(null);
    setNotice(null);
    setUploading(true);
    try {
      const resp = await uploadDocuments(session.session_id, selectedFiles);
      setUploads((prev) => [...prev, ...resp.documents]);
      setSelectedFiles([]);
      const refreshed = await getSession(session.session_id);
      setSession(refreshed);
      setNotice(`Processed ${resp.documents.length} document(s).`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Upload failed.");
    } finally {
      setUploading(false);
    }
  }

  async function handleRunResearch(e: FormEvent) {
    e.preventDefault();
    if (!session) {
      setError("Create a research session first.");
      return;
    }
    if (!question.trim()) {
      setError("Enter a research question.");
      return;
    }
    setError(null);
    setNotice(null);
    setRunFailed(false);
    setCancelled(false);
    setCancelling(false);
    setRunning(true);
    const controller = new AbortController();
    abortControllerRef.current = controller;
    try {
      const data = await runResearch(
        session.session_id,
        question.trim(),
        researchMode,
        controller.signal
      );
      if (data.status === "cancelled") {
        setCancelled(true);
        setNotice("Research run cancelled.");
        return;
      }
      window.localStorage.removeItem(SELECTED_RUN_KEY);
      setResult(data);
      const [refreshed, runs] = await Promise.all([
        getSession(session.session_id),
        listSessionRuns(session.session_id),
      ]);
      setSession(refreshed);
      setHistory(runs);
      refreshAllReports().catch(() => {});
      setNotice("Swarm research completed.");
    } catch (err) {
      if (err instanceof DOMException && err.name === "AbortError") {
        setCancelled(true);
        setNotice("Cancellation requested. Any active backend worker will stop at the next safe checkpoint.");
        return;
      }
      setRunFailed(true);
      setError(err instanceof Error ? err.message : "Research run failed.");
    } finally {
      abortControllerRef.current = null;
      setRunning(false);
      setCancelling(false);
    }
  }

  async function handleStopResearch() {
    if (!session || !running || cancelling) return;
    setCancelling(true);
    setError(null);
    setNotice("Cancelling research… waiting for active worker to reach a safe checkpoint.");
    try {
      await cancelResearch(session.session_id);
    } catch {
      // Backend run may have already finished; proceed to abort local fetch.
    } finally {
      abortControllerRef.current?.abort();
    }
  }

  const deliverableText =
    result == null
      ? ""
      : typeof result.deliverable === "string"
        ? result.deliverable
        : Object.entries(result.deliverable)
            .map(([name, body]) => `### ${name}\n\n${body}`)
            .join("\n\n---\n\n");

  const sessionState: AgentState =
    session?.research_status === "completed"
      ? "completed"
      : session?.research_status === "failed"
        ? "failed"
        : session?.research_status === "running" || running
          ? "running"
          : "idle";

  if (firebaseEnabled && authLoading) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[#111827] text-slate-200">
        <div className="flex items-center gap-2.5 text-sm">
          <Loader2 className="h-4 w-4 animate-spin text-indigo-400" />
          <span>Checking authentication…</span>
        </div>
      </div>
    );
  }

  if (firebaseEnabled && !authUser) {
    return <AuthGate />;
  }

  return (
    <div className="flex min-h-screen bg-[#111827] text-slate-100">
      {/* Sidebar */}
      <aside className="hidden w-64 shrink-0 flex-col border-r border-[#2A3850] bg-[#141d2e] lg:flex">
        <div className="flex items-center gap-3 border-b border-[#2A3850] px-5 py-5">
          <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-indigo-500 to-violet-600 shadow-lg shadow-indigo-500/20">
            <Layers className="h-5 w-5 text-white" />
          </div>
          <div>
            <h1 className="text-base font-semibold tracking-tight text-white">
              IrysMind
            </h1>
            <p className="text-[11px] text-slate-300">
              AI Research Command Center
            </p>
          </div>
        </div>

        <nav className="flex-1 space-y-1 p-3">
          {[
            { id: "research" as const, label: "New Research", icon: Sparkles, count: null },
            {
              id: "documents" as const,
              label: "Documents",
              icon: FileText,
              count: uploads.length || session?.uploaded_document_count || 0,
            },
            {
              id: "history" as const,
              label: "Research History",
              icon: History,
              count: history.length,
            },
            {
              id: "reports" as const,
              label: "Reports",
              icon: FileBarChart2,
              count: allReports.length,
            },
          ].map((item) => {
            const Icon = item.icon;
            const active = activeTab === item.id;
            return (
              <button
                key={item.id}
                onClick={() => setActiveTab(item.id)}
                className={`flex w-full items-center justify-between rounded-lg px-3 py-2.5 text-sm font-medium transition ${
                  active
                    ? "bg-indigo-500/15 text-indigo-200 ring-1 ring-inset ring-indigo-500/30"
                    : "text-slate-300 hover:bg-slate-800/60 hover:text-slate-200"
                }`}
              >
                <span className="flex items-center gap-2.5">
                  <Icon className="h-4 w-4" />
                  {item.label}
                </span>
                {item.count !== null && item.count > 0 && (
                  <span className="rounded-md bg-slate-800 px-1.5 py-0.5 text-[11px] text-slate-300">
                    {item.count}
                  </span>
                )}
              </button>
            );
          })}
        </nav>

        <div className="border-t border-[#2A3850] p-4">
          <div className="rounded-xl border border-[#2A3850] bg-slate-900/60 p-3">
            <div className="mb-2 flex items-center justify-between">
              <span className="text-[11px] font-medium uppercase tracking-wider text-slate-300">
                Active Session
              </span>
              <StatusPill state={sessionState} />
            </div>
            <p className="truncate font-mono text-xs text-slate-300">
              {restoring
                ? "Restoring session…"
                : session
                  ? session.session_id
                  : "No session created"}
            </p>
            <button
              onClick={handleCreateSession}
              disabled={creating}
              className="mt-3 inline-flex w-full items-center justify-center gap-1.5 rounded-lg bg-gradient-to-r from-indigo-600 to-violet-600 px-3 py-2 text-xs font-medium text-white shadow-sm shadow-indigo-500/20 transition hover:from-indigo-500 hover:to-violet-500 disabled:opacity-50"
            >
              {creating ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Plus className="h-3.5 w-3.5" />}
              New Session
            </button>
          </div>
          {authUser && (
            <div className="mt-3 flex items-center justify-between gap-2 rounded-xl border border-[#2A3850] bg-slate-900/60 px-3 py-2">
              <span className="truncate text-[11px] text-slate-300" title={authUser.email ?? authUser.uid}>
                {authUser.email ?? authUser.uid}
              </span>
              <button
                onClick={() => {
                  logoutFirebase().catch(() => {});
                }}
                className="inline-flex shrink-0 items-center gap-1 rounded-md border border-[#2A3850] px-2 py-1 text-[11px] font-medium text-slate-200 transition hover:bg-slate-800"
                title="Sign out"
              >
                <LogOut className="h-3 w-3" />
                Sign Out
              </button>
            </div>
          )}
        </div>
      </aside>

      {/* Main Content */}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-10 border-b border-[#2A3850] bg-[#111827]/90 backdrop-blur">
          <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-3 px-6 py-4">
            <div>
              <h2 className="text-lg font-semibold text-white">
                {activeTab === "research" && "Research Workspace"}
                {activeTab === "documents" && "Source Documents"}
                {activeTab === "history" && "Research History"}
                {activeTab === "reports" && "Reports"}
              </h2>
              <p className="text-xs text-slate-300">
                Stateful multi-agent analysis with provenance &amp; contradiction tracking
              </p>
            </div>
            <div className="flex items-center gap-3">
              <div className="flex gap-1 rounded-lg border border-[#2A3850] bg-slate-900/70 p-1 lg:hidden">
                {(["research", "documents", "history", "reports"] as const).map((t) => (
                  <button
                    key={t}
                    onClick={() => setActiveTab(t)}
                    className={`rounded-md px-2.5 py-1 text-xs font-medium capitalize ${
                      activeTab === t ? "bg-indigo-600 text-white" : "text-slate-300"
                    }`}
                  >
                    {t}
                  </button>
                ))}
              </div>
              {session && (
                <span className="hidden rounded-lg border border-[#2A3850] bg-slate-900/80 px-3 py-1.5 font-mono text-xs text-slate-300 sm:inline-flex">
                  {session.session_id.slice(0, 12)}…
                </span>
              )}
              <button
                onClick={handleCreateSession}
                disabled={creating}
                className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3.5 py-2 text-xs font-medium text-white transition hover:bg-indigo-500 disabled:opacity-50 lg:hidden"
              >
                {creating ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Plus className="h-3.5 w-3.5" />}
                New Session
              </button>
            </div>
          </div>
        </header>

        <main className="mx-auto w-full max-w-6xl flex-1 space-y-6 px-6 py-6">
          {error && (
            <div className="flex items-center gap-2.5 rounded-xl border border-rose-500/40 bg-rose-500/10 px-4 py-3 text-sm text-rose-200">
              <AlertTriangle className="h-4 w-4 shrink-0 text-rose-400" />
              <span>{error}</span>
            </div>
          )}
          {notice && !error && (
            <div className="flex items-center gap-2.5 rounded-xl border border-emerald-500/30 bg-emerald-500/10 px-4 py-3 text-sm text-emerald-200">
              <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-400" />
              <span>{notice}</span>
            </div>
          )}

          {/* Swarm Pipeline Visualization (New Research only) */}
          {activeTab === "research" && (() => {
            const isFallback = result?.mode === "deterministic_fallback";
            const isLightweightView =
              researchMode === "lightweight" ||
              result?.mode === "lightweight" ||
              isFallback;
            const stages = isLightweightView ? LIGHTWEIGHT_STAGES : SWARM_AGENTS;
            return (
              <section className="print-hidden rounded-2xl border border-[#2A3850] bg-[#182235] p-5 shadow-lg shadow-black/20">
                <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-300">
                      {isLightweightView ? "Lightweight Research Pipeline" : "Stateful Swarm Pipeline"}
                    </h3>
                    <p className="text-xs text-slate-400">
                      {isLightweightView
                        ? "Single-call mode (fallback if provider fails)"
                        : "Reflects live execution state for the active research run"}
                    </p>
                  </div>
                  {isFallback ? (
                    <span className="inline-flex items-center gap-1.5 rounded-full border border-amber-500/40 bg-amber-500/15 px-2.5 py-0.5 text-[11px] font-medium text-amber-300">
                      <AlertTriangle className="h-3 w-3" />
                      Fallback
                    </span>
                  ) : (
                    <StatusPill state={swarmState} />
                  )}
                </div>
                <div
                  className={`grid gap-3 sm:grid-cols-2 ${
                    isLightweightView ? "lg:grid-cols-4" : "lg:grid-cols-5"
                  }`}
                >
                  {stages.map((agent, idx) => {
                    const Icon = agent.icon;
                    return (
                      <div key={agent.id} className="relative flex items-center gap-2">
                        <div
                          className={`w-full rounded-xl border p-3.5 transition ${
                            isFallback
                              ? "border-amber-500/30 bg-amber-500/5"
                              : swarmState === "running"
                                ? "border-indigo-500/40 bg-indigo-500/10"
                                : swarmState === "completed"
                                  ? "border-emerald-500/30 bg-emerald-500/5"
                                  : swarmState === "failed"
                                    ? "border-rose-500/30 bg-rose-500/5"
                                    : "border-[#2A3850] bg-slate-900/50"
                          }`}
                        >
                          <div className="mb-2 flex items-center justify-between">
                            <Icon className="h-4 w-4 text-indigo-300" />
                            {isFallback ? (
                              <span className="rounded-full border border-amber-500/40 bg-amber-500/15 px-2 py-0.5 text-[11px] font-medium text-amber-300">
                                Fallback
                              </span>
                            ) : (
                              <StatusPill state={swarmState} />
                            )}
                          </div>
                          <p className="text-sm font-medium text-white">{agent.name}</p>
                          <p className="mt-0.5 text-[11px] text-slate-300">{agent.role}</p>
                        </div>
                        {idx < stages.length - 1 && (
                          <ArrowRight className="hidden h-4 w-4 shrink-0 text-slate-600 lg:block" />
                        )}
                      </div>
                    );
                  })}
                </div>
              </section>
            );
          })()}

          {activeTab === "research" && (
            <>
              {/* Composer & Upload */}
              <section className="grid gap-5 lg:grid-cols-12">
                <form
                  onSubmit={handleRunResearch}
                  className="flex flex-col rounded-2xl border border-[#2A3850] bg-[#182235] p-5 shadow-lg shadow-black/20 lg:col-span-7"
                >
                  <div className="mb-3 flex items-center justify-between">
                    <h3 className="flex items-center gap-2 text-sm font-semibold text-white">
                      <Search className="h-4 w-4 text-indigo-400" />
                      Research Question
                    </h3>
                    <span className="text-[11px] text-slate-400">
                      Session docs: {session?.uploaded_document_count ?? 0}
                    </span>
                  </div>
                  <label htmlFor="research-question-input" className="sr-only">
                    Research question
                  </label>
                  <textarea
                    id="research-question-input"
                    name="question"
                    rows={5}
                    value={question}
                    onChange={(e) => setQuestion(e.target.value)}
                    placeholder="Ask a complex question across your uploaded documents — e.g., compare obligations, verify numeric claims, and surface contradictions or missing evidence."
                    className="w-full flex-1 resize-none rounded-xl border border-[#2A3850] bg-[#111827] p-3.5 text-sm leading-relaxed text-slate-100 placeholder-slate-400 focus:border-indigo-500 focus:outline-none focus:ring-1 focus:ring-indigo-500/40"
                  />
                  <div className="mt-4 flex flex-wrap items-center justify-between gap-3">
                    <div className="flex items-center gap-2">
                      <label htmlFor="research-mode-select" className="text-xs text-slate-300">
                        Mode:
                      </label>
                      <select
                        id="research-mode-select"
                        name="mode"
                        value={researchMode}
                        onChange={(e) => setResearchMode(e.target.value as "lightweight" | "full")}
                        className="rounded-lg border border-[#2A3850] bg-[#111827] px-2.5 py-1.5 text-xs text-slate-100 focus:border-indigo-500 focus:outline-none"
                      >
                        <option value="lightweight">Lightweight (Demo)</option>
                        <option value="full">Full Swarm</option>
                      </select>
                    </div>
                    <div className="flex items-center gap-2">
                      {running && (
                        <button
                          type="button"
                          onClick={handleStopResearch}
                          disabled={cancelling}
                          className="inline-flex items-center gap-1.5 rounded-xl border border-rose-500/40 bg-rose-500/15 px-4 py-2.5 text-sm font-medium text-rose-200 transition hover:bg-rose-500/25 disabled:opacity-50"
                        >
                          {cancelling ? (
                            <Loader2 className="h-4 w-4 animate-spin" />
                          ) : (
                            <XCircle className="h-4 w-4" />
                          )}
                          {cancelling ? "Cancelling…" : "Stop Research"}
                        </button>
                      )}
                      <button
                        type="submit"
                        disabled={running || cancelling || !session}
                        className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-indigo-600 to-violet-600 px-5 py-2.5 text-sm font-medium text-white shadow-md shadow-indigo-500/20 transition hover:from-indigo-500 hover:to-violet-500 disabled:opacity-40"
                      >
                        {running ? (
                          <Loader2 className="h-4 w-4 animate-spin" />
                        ) : (
                          <Sparkles className="h-4 w-4" />
                        )}
                        {cancelling
                          ? "Cancelling…"
                          : running
                            ? "Running Swarm…"
                            : "Run Research"}
                      </button>
                    </div>
                  </div>
                </form>

                <form
                  onSubmit={handleUpload}
                  className="flex flex-col rounded-2xl border border-[#2A3850] bg-[#182235] p-5 shadow-lg shadow-black/20 lg:col-span-5"
                >
                  <h3 className="mb-1 flex items-center gap-2 text-sm font-semibold text-white">
                    <Upload className="h-4 w-4 text-violet-400" />
                    Source Documents
                  </h3>
                  <p className="mb-4 text-xs text-slate-300">
                    PDF, DOCX, and XLSX · max 15 MB per file
                  </p>
                  <label htmlFor="source-documents-input" className="sr-only">
                    Upload source documents (PDF, DOCX, or XLSX)
                  </label>
                  <div className="rounded-xl border border-dashed border-slate-700 bg-[#111827] p-4">
                    <input
                      id="source-documents-input"
                      name="files"
                      type="file"
                      multiple
                      accept=".pdf,.docx,.xlsx"
                      onChange={(e) => setSelectedFiles(Array.from(e.target.files ?? []))}
                      className="block w-full cursor-pointer text-xs text-slate-300 file:mr-3 file:rounded-lg file:border-0 file:bg-slate-800 file:px-3 py-1.5 file:text-xs file:font-medium file:text-slate-100 hover:file:bg-slate-700"
                    />
                    {selectedFiles.length > 0 && (
                      <p className="mt-2 text-[11px] text-indigo-300">
                        {selectedFiles.length} file(s) selected
                      </p>
                    )}
                  </div>
                  <button
                    type="submit"
                    disabled={uploading || !session}
                    className="mt-4 inline-flex w-fit items-center gap-2 rounded-xl border border-slate-700 bg-slate-800 px-4 py-2 text-sm font-medium text-white transition hover:bg-slate-700 disabled:opacity-40"
                  >
                    {uploading ? <Loader2 className="h-4 w-4 animate-spin" /> : <Upload className="h-4 w-4" />}
                    {uploading ? "Uploading…" : "Upload & Ingest"}
                  </button>

                  {uploads.length > 0 && (
                    <ul className="mt-4 max-h-32 space-y-2 overflow-auto border-t border-[#2A3850] pt-3">
                      {uploads.map((doc, idx) => (
                        <li
                          key={`${doc.document_id ?? doc.filename}-${idx}`}
                          className="flex items-center justify-between gap-2 text-xs"
                        >
                          <span className="flex items-center gap-1.5 truncate text-slate-200">
                            <FileText className="h-3.5 w-3.5 shrink-0 text-slate-300" />
                            {doc.filename}
                          </span>
                          <span
                            className={`shrink-0 rounded-md px-2 py-0.5 text-[11px] ${
                              doc.ingestion_status === "ingested"
                                ? "bg-emerald-500/15 text-emerald-300"
                                : "bg-rose-500/15 text-rose-300"
                            }`}
                          >
                            {doc.ingestion_status}
                          </span>
                        </li>
                      ))}
                    </ul>
                  )}
                </form>
              </section>

              {/* Empty state before results */}
              {!result && !running && (
                <section className="rounded-2xl border border-dashed border-[#2A3850] bg-[#141d2e]/60 px-6 py-12 text-center">
                  <Brain className="mx-auto mb-3 h-8 w-8 text-indigo-400/70" />
                  <h3 className="text-sm font-semibold text-slate-200">
                    Ready for Stateful Research
                  </h3>
                  <p className="mx-auto mt-1 max-w-md text-xs text-slate-300">
                    Create a session, upload PDF, DOCX, or XLSX sources, and run a research
                    question to inspect the executive summary, verified evidence, provenance, and
                    contradictions.
                  </p>
                </section>
              )}

              {/* Results */}
              {result && (
                <div className="space-y-6">
                  {/* Print-only Report Header */}
                  <section className="print-only mb-6 border-b border-slate-300 pb-4">
                    <h1 className="text-2xl font-bold text-slate-900">
                      IrysMind Research Report
                    </h1>
                    <div className="mt-2 grid grid-cols-2 gap-x-6 gap-y-1 text-xs text-slate-700">
                      <p>
                        <strong>Session ID:</strong> {result.session_id}
                      </p>
                      <p>
                        <strong>Mode:</strong>{" "}
                        {result.mode === "deterministic_fallback"
                          ? "Deterministic Fallback — Not AI-verified"
                          : result.mode === "lightweight"
                            ? "Lightweight Mode"
                            : "Full Swarm Mode"}
                      </p>
                      <p>
                        <strong>Documents Used:</strong>{" "}
                        {result.documents_used.length > 0
                          ? result.documents_used.join(", ")
                          : "None"}
                      </p>
                      <p>
                        <strong>Total Tokens Used:</strong>{" "}
                        {result.total_tokens_used.toLocaleString()}
                      </p>
                      <p>
                        <strong>Exported At:</strong> {new Date().toLocaleString()}
                      </p>
                    </div>
                    <div className="mt-3 rounded border border-slate-300 p-3 text-xs text-slate-800">
                      <strong>Research Question:</strong> {result.question}
                    </div>
                  </section>

                  {/* KPI Strip */}
                  <section className="grid grid-cols-2 gap-3 sm:grid-cols-4 lg:grid-cols-7">
                    {[
                      ["Verified", result.category_counts.verified_evidence, "text-emerald-300"],
                      ["Unverified", result.category_counts.unverified_evidence, "text-amber-300"],
                      ["Analysis", result.category_counts.analysis, "text-sky-300"],
                      ["Strategy", result.category_counts.strategy, "text-indigo-300"],
                      ["Gaps", result.category_counts.gap, "text-rose-300"],
                      ["Disputed", result.category_counts.disputed, "text-orange-300"],
                      ["Open Signals", result.category_counts.unresolved_signals, "text-pink-300"],
                    ].map(([label, value, color]) => (
                      <div
                        key={label as string}
                        className="rounded-xl border border-[#2A3850] bg-[#182235] p-3.5"
                      >
                        <p className="text-[11px] font-medium text-slate-300">{label}</p>
                        <p className={`mt-1 text-2xl font-semibold tracking-tight ${color}`}>
                          {value}
                        </p>
                      </div>
                    ))}
                  </section>

                  {/* Executive Summary */}
                  <section className="rounded-2xl border border-indigo-500/25 bg-[#182235] p-6 shadow-lg shadow-black/20">
                    <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                      <h3 className="flex items-center gap-2 text-sm font-semibold text-white">
                        <Sparkles className="h-4 w-4 text-indigo-400" />
                        Executive Summary &amp; Final Deliverable
                      </h3>
                      <div className="flex flex-wrap items-center gap-2">
                        {result.mode === "deterministic_fallback" && (
                          <span className="rounded-md border border-amber-500/40 bg-amber-500/15 px-2.5 py-1 text-[11px] font-medium text-amber-300">
                            Deterministic Fallback (not AI-verified)
                          </span>
                        )}
                        {result.mode === "lightweight" && (
                          <span className="rounded-md border border-indigo-500/35 bg-indigo-500/15 px-2.5 py-1 text-[11px] font-medium text-indigo-300">
                            Lightweight Mode
                          </span>
                        )}
                        <span className="rounded-md border border-[#2A3850] bg-slate-900/70 px-2.5 py-1 text-[11px] text-slate-300">
                          Iteration {result.iteration} · {result.total_tokens_used.toLocaleString()}{" "}
                          tokens · {result.documents_used.length} doc(s)
                        </span>
                        <button
                          type="button"
                          onClick={() => window.print()}
                          className="print-hidden inline-flex items-center gap-1.5 rounded-lg border border-[#2A3850] bg-slate-800 px-3 py-1.5 text-xs font-medium text-slate-100 transition hover:bg-slate-700"
                        >
                          <Printer className="h-3.5 w-3.5" />
                          Export PDF
                        </button>
                      </div>
                    </div>
                    <pre className="max-h-96 overflow-auto whitespace-pre-wrap rounded-xl border border-[#2A3850] bg-[#111827] p-4 font-sans text-sm leading-relaxed text-slate-200">
                      {deliverableText || "(No deliverable text returned.)"}
                    </pre>
                  </section>

                  {/* Evidence & Provenance */}
                  <section className="rounded-2xl border border-[#2A3850] bg-[#182235] p-6">
                    <h3 className="mb-4 text-sm font-semibold text-white">
                      Evidence, Findings &amp; Provenance ({result.findings.length})
                    </h3>
                    {result.findings.length === 0 ? (
                      <p className="text-sm text-slate-300">No blackboard entries recorded.</p>
                    ) : (
                      <div className="grid gap-3 md:grid-cols-2">
                        {result.findings.map((f) => {
                          const meta = CATEGORY_META[f.category] ?? CATEGORY_META.other;
                          return (
                            <article
                              key={f.id}
                              className={`rounded-xl border border-[#2A3850] border-l-4 ${meta.border} bg-[#111827]/90 p-4`}
                            >
                              <div className="mb-2 flex flex-wrap items-center gap-2">
                                <span className="rounded bg-slate-800 px-1.5 py-0.5 font-mono text-[11px] text-slate-300">
                                  {f.id}
                                </span>
                                <CategoryBadge finding={f} />
                                {f.status === "disputed" && (
                                  <span className="rounded-full border border-orange-500/40 bg-orange-500/15 px-2 py-0.5 text-[11px] font-medium text-orange-300">
                                    Disputed
                                  </span>
                                )}
                                <span className="ml-auto text-[11px] text-slate-400">
                                  {result.mode === "deterministic_fallback"
                                    ? "Confidence: Not scored"
                                    : f.confidence === null
                                      ? "Confidence: N/A"
                                      : `Model-reported confidence: ${(f.confidence * 100).toFixed(0)}%`}
                                </span>
                              </div>
                              <p className="text-sm leading-relaxed text-slate-200">
                                {f.content}
                              </p>
                              {f.source && (
                                <div className="mt-3 space-y-1.5 border-t border-[#2A3850] pt-2 text-[11px] text-slate-300">
                                  <p className="flex flex-wrap items-center gap-x-2 gap-y-1">
                                    <span>
                                      Source:{" "}
                                      <span className="font-medium text-slate-200">
                                        {displayDocName(f.source.document)}
                                      </span>
                                      {f.source.section ? ` / ${f.source.section}` : ""}
                                      {typeof f.source.page === "number" &&
                                      Number.isInteger(f.source.page) &&
                                      f.source.page > 0
                                        ? ` · Page ${f.source.page}`
                                        : ""}
                                      {f.source.evidence ? ` — "${f.source.evidence}"` : ""}
                                    </span>
                                    {f.source.source_match && (
                                      <span
                                        className={`inline-flex rounded-full border px-2 py-0.5 text-[10px] font-medium ${
                                          f.source.source_match === "matched"
                                            ? "border-sky-500/30 bg-sky-500/10 text-sky-300"
                                            : f.source.source_match === "unmatched"
                                              ? "border-amber-500/30 bg-amber-500/10 text-amber-300"
                                              : "border-slate-600 bg-slate-800/70 text-slate-300"
                                        }`}
                                      >
                                        {f.source.source_match === "matched"
                                          ? "Quote found in source"
                                          : f.source.source_match === "unmatched"
                                            ? "Quote not found in source"
                                            : "No quote provided"}
                                      </span>
                                    )}
                                  </p>
                                </div>
                              )}
                            </article>
                          );
                        })}
                      </div>
                    )}
                  </section>

                  {/* Contradiction Explorer */}
                  <ContradictionExplorer
                    findings={result.findings}
                    contradictingRelationships={result.contradicting_relationships}
                    unresolvedSignals={result.unresolved_signals}
                    isFallback={result.mode === "deterministic_fallback"}
                  />

                  {/* Relationships + Disputed & Signals */}
                  <section className="grid gap-5 lg:grid-cols-2">
                    <div className="rounded-2xl border border-[#2A3850] bg-[#182235] p-5">
                      <h3 className="mb-4 flex items-center gap-2 text-sm font-semibold text-white">
                        <GitBranch className="h-4 w-4 text-indigo-400" />
                        Supporting &amp; Contradicting Relationships
                      </h3>
                      <div className="space-y-4">
                        <div>
                          <p className="mb-2 text-xs font-medium text-emerald-300">
                            Supporting ({result.supporting_relationships.length})
                          </p>
                          {result.supporting_relationships.length === 0 ? (
                            <p className="text-xs text-slate-400">None recorded.</p>
                          ) : (
                            <ul className="space-y-2">
                              {result.supporting_relationships.map((r, i) => (
                                <li
                                  key={i}
                                  className="flex items-center gap-2 rounded-lg border border-emerald-500/20 bg-emerald-500/5 px-3 py-2 font-mono text-xs text-emerald-200"
                                >
                                  <span>{r.from_entry_id}</span>
                                  <ArrowRight className="h-3.5 w-3.5 text-emerald-400" />
                                  <span className="text-[11px] font-sans text-emerald-300/80">
                                    supports
                                  </span>
                                  <ArrowRight className="h-3.5 w-3.5 text-emerald-400" />
                                  <span>{r.to_entry_id}</span>
                                </li>
                              ))}
                            </ul>
                          )}
                        </div>
                        <div>
                          <p className="mb-2 text-xs font-medium text-rose-300">
                            Contradicting ({result.contradicting_relationships.length})
                          </p>
                          {result.contradicting_relationships.length === 0 ? (
                            <p className="text-xs text-slate-400">None recorded.</p>
                          ) : (
                            <ul className="space-y-2">
                              {result.contradicting_relationships.map((r, i) => (
                                <li
                                  key={i}
                                  className="flex items-center gap-2 rounded-lg border border-rose-500/25 bg-rose-500/5 px-3 py-2 font-mono text-xs text-rose-200"
                                >
                                  <span>{r.from_entry_id}</span>
                                  <ArrowRight className="h-3.5 w-3.5 text-rose-400" />
                                  <span className="text-[11px] font-sans text-rose-300/80">
                                    contradicts
                                  </span>
                                  <ArrowRight className="h-3.5 w-3.5 text-rose-400" />
                                  <span>{r.to_entry_id}</span>
                                </li>
                              ))}
                            </ul>
                          )}
                        </div>
                      </div>
                    </div>

                    <div className="rounded-2xl border border-[#2A3850] bg-[#182235] p-5">
                      <h3 className="mb-4 flex items-center gap-2 text-sm font-semibold text-white">
                        <AlertTriangle className="h-4 w-4 text-amber-400" />
                        Disputed Findings &amp; Unresolved Signals
                      </h3>
                      <div className="space-y-4">
                        <div>
                          <p className="mb-2 text-xs font-medium text-orange-300">
                            Disputed Entries ({result.disputed_entries.length})
                          </p>
                          {result.disputed_entries.length === 0 ? (
                            <p className="text-xs text-slate-400">None.</p>
                          ) : (
                            <ul className="space-y-2">
                              {result.disputed_entries.map((d) => (
                                <li
                                  key={d.id}
                                  className="rounded-lg border border-orange-500/25 bg-orange-500/5 px-3 py-2 text-xs text-slate-200"
                                >
                                  <span className="mr-1.5 font-mono text-orange-300">{d.id}:</span>
                                  {d.content}
                                </li>
                              ))}
                            </ul>
                          )}
                        </div>
                        <div>
                          <p className="mb-2 text-xs font-medium text-pink-300">
                            Unresolved Signals ({result.unresolved_signals.length})
                          </p>
                          {result.unresolved_signals.length === 0 ? (
                            <p className="text-xs text-slate-400">None.</p>
                          ) : (
                            <ul className="space-y-2">
                              {result.unresolved_signals.map((s) => (
                                <li
                                  key={s.id}
                                  className="rounded-lg border border-pink-500/25 bg-pink-500/5 px-3 py-2 text-xs text-slate-200"
                                >
                                  <span className="mr-1.5 font-mono text-pink-300">
                                    [{s.priority}] {s.id}:
                                  </span>
                                  {s.content}
                                </li>
                              ))}
                            </ul>
                          )}
                        </div>
                      </div>
                    </div>
                  </section>
                </div>
              )}
            </>
          )}

          {activeTab === "documents" && (
            <section className="rounded-2xl border border-[#2A3850] bg-[#182235] p-6">
              <h3 className="mb-4 text-sm font-semibold text-white">
                Uploaded Session Documents ({uploads.length})
              </h3>
              {uploads.length === 0 ? (
                <p className="text-sm text-slate-300">
                  No documents uploaded in this session yet. Switch to New Research to upload PDF,
                  DOCX, or XLSX files.
                </p>
              ) : (
                <div className="space-y-2.5">
                  {uploads.map((doc, idx) => (
                    <div
                      key={`${doc.document_id ?? doc.filename}-${idx}`}
                      className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-[#2A3850] bg-[#111827] px-4 py-3 text-sm"
                    >
                      <div className="flex items-center gap-3">
                        <FileText className="h-4 w-4 text-indigo-400" />
                        <div>
                          <p className="font-medium text-slate-100">{doc.filename}</p>
                          <p className="text-xs uppercase text-slate-400">
                            {doc.file_type} · {doc.extracted_text_length.toLocaleString()} chars
                          </p>
                        </div>
                      </div>
                      <span
                        className={`rounded-full px-2.5 py-0.5 text-xs font-medium ${
                          doc.ingestion_status === "ingested"
                            ? "bg-emerald-500/15 text-emerald-300"
                            : "bg-rose-500/15 text-rose-300"
                        }`}
                      >
                        {doc.ingestion_status}
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </section>
          )}

          {activeTab === "history" && (
            <div className="space-y-6">
              <section className="rounded-2xl border border-[#2A3850] bg-[#182235] p-6">
                <h3 className="mb-4 text-sm font-semibold text-white">
                  Saved Sessions ({savedSessions.length})
                </h3>
                {savedSessions.length === 0 ? (
                  <p className="text-sm text-slate-300">No saved sessions found.</p>
                ) : (
                  <div className="space-y-2.5">
                    {savedSessions.map((item) => {
                      const isCurrent = session?.session_id === item.session_id;
                      return (
                        <button
                          key={item.session_id}
                          onClick={async () => {
                            const seq = ++historyLoadSeqRef.current;
                            setError(null);
                            try {
                              window.localStorage.setItem(ACTIVE_SESSION_KEY, item.session_id);
                              window.localStorage.removeItem(SELECTED_RUN_KEY);
                              const [s, latest, runs] = await Promise.all([
                                getSession(item.session_id),
                                getSessionResult(item.session_id),
                                listSessionRuns(item.session_id),
                              ]);
                              if (seq !== historyLoadSeqRef.current) return;
                              setSession(s);
                              setUploads(
                                s.documents.map((d) => ({
                                  session_id: s.session_id,
                                  document_id: d.document_id,
                                  filename: d.filename,
                                  file_type: d.file_type,
                                  extracted_text_length: d.extracted_text_length,
                                  ingestion_status: d.ingestion_status,
                                }))
                              );
                              setResult(latest);
                              setQuestion(latest?.question ?? "");
                              setHistory(runs);
                              setRunFailed(false);
                              setCancelled(false);
                              setActiveTab("research");
                            } catch (err) {
                              if (seq !== historyLoadSeqRef.current) return;
                              setError(
                                err instanceof Error ? err.message : "Failed to switch session."
                              );
                            }
                          }}
                          className={`block w-full rounded-xl border p-4 text-left transition ${
                            isCurrent
                              ? "border-indigo-500/50 bg-indigo-500/10"
                              : "border-[#2A3850] bg-[#111827] hover:border-indigo-500/40"
                          }`}
                        >
                          <div className="mb-1 flex items-center justify-between gap-2">
                            <span className="font-mono text-xs font-medium text-white">
                              {item.session_id}
                              {isCurrent && (
                                <span className="ml-2 font-sans text-[11px] text-indigo-300">
                                  (active)
                                </span>
                              )}
                            </span>
                            <span className="rounded-full border border-[#2A3850] bg-slate-800 px-2 py-0.5 text-[11px] capitalize text-slate-300">
                              {item.research_status}
                            </span>
                          </div>
                          {item.latest_question && (
                            <p className="mb-1 truncate text-xs text-slate-200">
                              {item.latest_question}
                            </p>
                          )}
                          <p className="text-[11px] text-slate-400">
                            {item.uploaded_document_count} doc(s) · {item.runs_count} run(s)
                          </p>
                        </button>
                      );
                    })}
                  </div>
                )}
              </section>

              <section className="rounded-2xl border border-[#2A3850] bg-[#182235] p-6">
                <h3 className="mb-4 text-sm font-semibold text-white">
                  Active Session Runs ({history.length})
                </h3>
              {history.length === 0 ? (
                <p className="text-sm text-slate-300">
                  No completed research runs in this browser session yet.
                </p>
              ) : (
                <div className="space-y-3">
                  {history.map((item) => (
                    <button
                      key={item.run_id}
                      onClick={async () => {
                        if (!session) return;
                        const seq = ++historyLoadSeqRef.current;
                        setError(null);
                        try {
                          const loaded = await getSessionRun(session.session_id, item.run_id);
                          if (seq !== historyLoadSeqRef.current) return;
                          window.localStorage.setItem(SELECTED_RUN_KEY, item.run_id);
                          setQuestion(loaded.question);
                          setResult(loaded);
                          setRunFailed(false);
                          setActiveTab("research");
                        } catch (err) {
                          if (seq !== historyLoadSeqRef.current) return;
                          setError(
                            err instanceof Error ? err.message : "Failed to load research run."
                          );
                        }
                      }}
                      className="block w-full rounded-xl border border-[#2A3850] bg-[#111827] p-4 text-left transition hover:border-indigo-500/40"
                    >
                      <div className="mb-1 flex items-center justify-between gap-2">
                        <span className="truncate text-sm font-medium text-white">
                          {item.question}
                        </span>
                        <span className="rounded-full border border-[#2A3850] bg-slate-800 px-2 py-0.5 text-[11px] text-slate-300">
                          {item.mode === "deterministic_fallback"
                            ? "Fallback"
                            : item.mode === "lightweight"
                              ? "Lightweight"
                              : "Full Swarm"}
                        </span>
                      </div>
                      <p className="text-xs text-slate-300">
                        {item.documents_count} doc(s) · {item.entries_count} entries ·{" "}
                        {item.total_tokens_used.toLocaleString()} tokens
                      </p>
                    </button>
                  ))}
                </div>
              )}
              </section>
            </div>
          )}

          {activeTab === "reports" && (
            selectedReport ? (() => {
              const r = selectedReport.data;
              const meta = selectedReport.meta;
              const rawTs = meta.created_at;
              const formattedDate =
                rawTs.length >= 15
                  ? `${rawTs.slice(0, 4)}-${rawTs.slice(4, 6)}-${rawTs.slice(6, 8)} ${rawTs.slice(9, 11)}:${rawTs.slice(11, 13)} UTC`
                  : rawTs || "Unknown date";
              const modeLabel =
                r.mode === "deterministic_fallback"
                  ? "Deterministic Fallback — Not AI-verified"
                  : r.mode === "lightweight"
                    ? "Lightweight Mode"
                    : "Full Swarm Mode";
              const reportDeliverable =
                typeof r.deliverable === "string"
                  ? r.deliverable
                  : Object.entries(r.deliverable)
                      .map(([name, body]) => `### ${name}\n\n${body}`)
                      .join("\n\n---\n\n");
              return (
                <div className="space-y-6">
                  <div className="print-hidden flex flex-wrap items-center justify-between gap-3">
                    <button
                      type="button"
                      onClick={() => setSelectedReport(null)}
                      className="inline-flex items-center gap-1.5 rounded-lg border border-[#2A3850] bg-slate-800 px-3.5 py-2 text-xs font-medium text-slate-100 transition hover:bg-slate-700"
                    >
                      ← Back to Reports
                    </button>
                    <button
                      type="button"
                      onClick={() => window.print()}
                      className="inline-flex items-center gap-1.5 rounded-lg bg-gradient-to-r from-indigo-600 to-violet-600 px-4 py-2 text-xs font-medium text-white shadow-md shadow-indigo-500/20 transition hover:from-indigo-500 hover:to-violet-500"
                    >
                      <Printer className="h-3.5 w-3.5" />
                      Export PDF
                    </button>
                  </div>

                  {/* Report Header */}
                  <section className="rounded-2xl border border-[#2A3850] bg-[#182235] p-6">
                    <h2 className="text-xl font-semibold text-white">
                      IrysMind Research Report
                    </h2>
                    <div className="mt-3 grid gap-2 text-xs text-slate-300 sm:grid-cols-2 lg:grid-cols-4">
                      <p>
                        <strong className="text-slate-100">Session ID:</strong>{" "}
                        <span className="font-mono">{r.session_id}</span>
                      </p>
                      <p>
                        <strong className="text-slate-100">Run ID:</strong>{" "}
                        <span className="font-mono">{meta.run_id}</span>
                      </p>
                      <p>
                        <strong className="text-slate-100">Created:</strong> {formattedDate}
                      </p>
                      <p>
                        <strong className="text-slate-100">Mode:</strong> {modeLabel}
                      </p>
                      <p>
                        <strong className="text-slate-100">Documents:</strong>{" "}
                        {r.documents_used.length > 0
                          ? r.documents_used.map((d) => displayDocName(d)).join(", ")
                          : "None"}
                      </p>
                      <p>
                        <strong className="text-slate-100">Total Tokens:</strong>{" "}
                        {r.total_tokens_used.toLocaleString()}
                      </p>
                    </div>
                    <div className="mt-4 rounded-xl border border-[#2A3850] bg-[#111827] p-4 text-sm text-slate-200">
                      <p className="mb-1 text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                        Research Question
                      </p>
                      <p>{r.question}</p>
                    </div>
                  </section>

                  {/* KPI Summary */}
                  <section className="grid grid-cols-2 gap-3 sm:grid-cols-4 lg:grid-cols-7">
                    {[
                      ["Verified", r.category_counts.verified_evidence, "text-emerald-300"],
                      ["Unverified", r.category_counts.unverified_evidence, "text-amber-300"],
                      ["Analysis", r.category_counts.analysis, "text-sky-300"],
                      ["Strategy", r.category_counts.strategy, "text-indigo-300"],
                      ["Gaps", r.category_counts.gap, "text-rose-300"],
                      ["Disputed", r.category_counts.disputed, "text-orange-300"],
                      ["Open Signals", r.category_counts.unresolved_signals, "text-pink-300"],
                    ].map(([label, value, color]) => (
                      <div
                        key={label as string}
                        className="rounded-xl border border-[#2A3850] bg-[#182235] p-3.5"
                      >
                        <p className="text-[11px] font-medium text-slate-300">{label}</p>
                        <p className={`mt-1 text-2xl font-semibold tracking-tight ${color}`}>
                          {value}
                        </p>
                      </div>
                    ))}
                  </section>

                  {/* Executive Summary */}
                  <section className="rounded-2xl border border-[#2A3850] bg-[#182235] p-6">
                    <h3 className="mb-3 flex items-center gap-2 text-sm font-semibold text-white">
                      <Sparkles className="h-4 w-4 text-indigo-400" />
                      Executive Summary &amp; Final Deliverable
                    </h3>
                    <pre className="max-h-none whitespace-pre-wrap rounded-xl border border-[#2A3850] bg-[#111827] p-4 font-sans text-sm leading-relaxed text-slate-200">
                      {reportDeliverable || "(No deliverable text returned.)"}
                    </pre>
                    {isPlaceholderSummary(reportDeliverable) && (
                      <p className="mt-2 text-xs text-amber-300/90">
                        Note: This saved run contains a placeholder summary from an earlier prompt version.
                      </p>
                    )}
                  </section>

                  {/* Evidence & Provenance */}
                  <section className="rounded-2xl border border-[#2A3850] bg-[#182235] p-6">
                    <h3 className="mb-4 text-sm font-semibold text-white">
                      Key Findings, Evidence &amp; Source Provenance ({r.findings.length})
                    </h3>
                    {r.findings.length === 0 ? (
                      <p className="text-sm text-slate-300">No entries recorded.</p>
                    ) : (
                      <div className="grid gap-3 md:grid-cols-2">
                        {r.findings.map((f) => {
                          const cat = CATEGORY_META[f.category] ?? CATEGORY_META.other;
                          return (
                            <article
                              key={f.id}
                              className={`rounded-xl border border-[#2A3850] border-l-4 ${cat.border} bg-[#111827]/90 p-4`}
                            >
                              <div className="mb-2 flex flex-wrap items-center gap-2">
                                <span className="rounded bg-slate-800 px-1.5 py-0.5 font-mono text-[11px] text-slate-300">
                                  {f.id}
                                </span>
                                <CategoryBadge finding={f} />
                                {f.status === "disputed" && (
                                  <span className="rounded-full border border-orange-500/40 bg-orange-500/15 px-2 py-0.5 text-[11px] font-medium text-orange-300">
                                    Disputed
                                  </span>
                                )}
                                <span className="ml-auto text-[11px] text-slate-400">
                                  {r.mode === "deterministic_fallback"
                                    ? "Confidence: Not scored"
                                    : f.confidence === null
                                      ? "Confidence: N/A"
                                      : `Model-reported confidence: ${(f.confidence * 100).toFixed(0)}%`}
                                </span>
                              </div>
                              <p className="text-sm leading-relaxed text-slate-200">{f.content}</p>
                              {f.source && (
                                <div className="mt-3 space-y-1.5 border-t border-[#2A3850] pt-2 text-[11px] text-slate-300">
                                  <p className="flex flex-wrap items-center gap-x-2 gap-y-1">
                                    <span>
                                      Source:{" "}
                                      <span className="font-medium text-slate-200">
                                        {displayDocName(f.source.document)}
                                      </span>
                                      {f.source.section ? ` / ${f.source.section}` : ""}
                                      {typeof f.source.page === "number" &&
                                      Number.isInteger(f.source.page) &&
                                      f.source.page > 0
                                        ? ` · Page ${f.source.page}`
                                        : ""}
                                      {f.source.evidence ? ` — "${f.source.evidence}"` : ""}
                                    </span>
                                    {f.source.source_match && (
                                      <span
                                        className={`inline-flex rounded-full border px-2 py-0.5 text-[10px] font-medium ${
                                          f.source.source_match === "matched"
                                            ? "border-sky-500/30 bg-sky-500/10 text-sky-300"
                                            : f.source.source_match === "unmatched"
                                              ? "border-amber-500/30 bg-amber-500/10 text-amber-300"
                                              : "border-slate-600 bg-slate-800/70 text-slate-300"
                                        }`}
                                      >
                                        {f.source.source_match === "matched"
                                          ? "Quote found in source"
                                          : f.source.source_match === "unmatched"
                                            ? "Quote not found in source"
                                            : "No quote provided"}
                                      </span>
                                    )}
                                  </p>
                                </div>
                              )}
                            </article>
                          );
                        })}
                      </div>
                    )}
                  </section>

                  {/* Contradiction Explorer */}
                  <ContradictionExplorer
                    findings={r.findings}
                    contradictingRelationships={r.contradicting_relationships}
                    unresolvedSignals={r.unresolved_signals}
                    isFallback={r.mode === "deterministic_fallback"}
                  />

                  {/* Relationships + Disputed & Unresolved */}
                  <section className="grid gap-5 lg:grid-cols-2">
                    <div className="rounded-2xl border border-[#2A3850] bg-[#182235] p-5">
                      <h3 className="mb-4 flex items-center gap-2 text-sm font-semibold text-white">
                        <GitBranch className="h-4 w-4 text-indigo-400" />
                        Supporting &amp; Contradicting Relationships
                      </h3>
                      <div className="space-y-4">
                        <div>
                          <p className="mb-2 text-xs font-medium text-emerald-300">
                            Supporting ({r.supporting_relationships.length})
                          </p>
                          {r.supporting_relationships.length === 0 ? (
                            <p className="text-xs text-slate-400">None recorded.</p>
                          ) : (
                            <ul className="space-y-2">
                              {r.supporting_relationships.map((rel, i) => (
                                <li
                                  key={i}
                                  className="flex items-center gap-2 rounded-lg border border-emerald-500/20 bg-emerald-500/5 px-3 py-2 font-mono text-xs text-emerald-200"
                                >
                                  <span>{rel.from_entry_id}</span>
                                  <ArrowRight className="h-3.5 w-3.5 text-emerald-400" />
                                  <span className="font-sans text-[11px] text-emerald-300/80">
                                    supports
                                  </span>
                                  <ArrowRight className="h-3.5 w-3.5 text-emerald-400" />
                                  <span>{rel.to_entry_id}</span>
                                </li>
                              ))}
                            </ul>
                          )}
                        </div>
                        <div>
                          <p className="mb-2 text-xs font-medium text-rose-300">
                            Contradicting ({r.contradicting_relationships.length})
                          </p>
                          {r.contradicting_relationships.length === 0 ? (
                            <p className="text-xs text-slate-400">None recorded.</p>
                          ) : (
                            <ul className="space-y-2">
                              {r.contradicting_relationships.map((rel, i) => (
                                <li
                                  key={i}
                                  className="flex items-center gap-2 rounded-lg border border-rose-500/25 bg-rose-500/5 px-3 py-2 font-mono text-xs text-rose-200"
                                >
                                  <span>{rel.from_entry_id}</span>
                                  <ArrowRight className="h-3.5 w-3.5 text-rose-400" />
                                  <span className="font-sans text-[11px] text-rose-300/80">
                                    contradicts
                                  </span>
                                  <ArrowRight className="h-3.5 w-3.5 text-rose-400" />
                                  <span>{rel.to_entry_id}</span>
                                </li>
                              ))}
                            </ul>
                          )}
                        </div>
                      </div>
                    </div>

                    <div className="rounded-2xl border border-[#2A3850] bg-[#182235] p-5">
                      <h3 className="mb-4 flex items-center gap-2 text-sm font-semibold text-white">
                        <AlertTriangle className="h-4 w-4 text-amber-400" />
                        Disputed Entries &amp; Unresolved Issues
                      </h3>
                      <div className="space-y-4">
                        <div>
                          <p className="mb-2 text-xs font-medium text-orange-300">
                            Disputed Entries ({r.disputed_entries.length})
                          </p>
                          {r.disputed_entries.length === 0 ? (
                            <p className="text-xs text-slate-400">None.</p>
                          ) : (
                            <ul className="space-y-2">
                              {r.disputed_entries.map((d) => (
                                <li
                                  key={d.id}
                                  className="rounded-lg border border-orange-500/25 bg-orange-500/5 px-3 py-2 text-xs text-slate-200"
                                >
                                  <span className="mr-1.5 font-mono text-orange-300">{d.id}:</span>
                                  {d.content}
                                </li>
                              ))}
                            </ul>
                          )}
                        </div>
                        <div>
                          <p className="mb-2 text-xs font-medium text-pink-300">
                            Unresolved Signals ({r.unresolved_signals.length})
                          </p>
                          {r.unresolved_signals.length === 0 ? (
                            <p className="text-xs text-slate-400">None.</p>
                          ) : (
                            <ul className="space-y-2">
                              {r.unresolved_signals.map((s) => (
                                <li
                                  key={s.id}
                                  className="rounded-lg border border-pink-500/25 bg-pink-500/5 px-3 py-2 text-xs text-slate-200"
                                >
                                  <span className="mr-1.5 font-mono text-pink-300">
                                    [{s.priority}] {s.id}:
                                  </span>
                                  {s.content}
                                </li>
                              ))}
                            </ul>
                          )}
                        </div>
                      </div>
                    </div>
                  </section>
                </div>
              );
            })() : (
              <div className="space-y-5">
                {/* Summary Cards */}
                <section className="grid grid-cols-1 gap-4 sm:grid-cols-3">
                  <div className="rounded-2xl border border-[#2A3850] bg-[#182235] p-5">
                    <p className="text-xs font-medium text-slate-300">Total Reports</p>
                    <p className="mt-1 text-3xl font-semibold text-white">{allReports.length}</p>
                  </div>
                  <div className="rounded-2xl border border-[#2A3850] bg-[#182235] p-5">
                    <p className="text-xs font-medium text-slate-300">Total Sessions</p>
                    <p className="mt-1 text-3xl font-semibold text-indigo-300">
                      {savedSessions.length}
                    </p>
                  </div>
                  <div className="rounded-2xl border border-[#2A3850] bg-[#182235] p-5">
                    <p className="text-xs font-medium text-slate-300">Saved Runs</p>
                    <p className="mt-1 text-3xl font-semibold text-emerald-300">
                      {allReports.length}
                    </p>
                  </div>
                </section>

                <section className="rounded-2xl border border-[#2A3850] bg-[#182235] p-6">
                  <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <h3 className="text-sm font-semibold text-white">
                        Saved Research Reports ({allReports.length})
                      </h3>
                      <p className="mt-0.5 text-xs text-slate-300">
                        All completed research runs across saved sessions, newest first
                      </p>
                    </div>
                    <button
                      type="button"
                      onClick={() => refreshAllReports()}
                      disabled={reportsLoading}
                      className="inline-flex items-center gap-1.5 rounded-lg border border-[#2A3850] bg-slate-800 px-3 py-1.5 text-xs font-medium text-slate-100 transition hover:bg-slate-700 disabled:opacity-50"
                    >
                      {reportsLoading && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                      Refresh
                    </button>
                  </div>

                  {reportsError && (
                    <div className="mb-4 flex items-center gap-2 rounded-xl border border-rose-500/40 bg-rose-500/10 px-4 py-3 text-sm text-rose-200">
                      <AlertTriangle className="h-4 w-4 shrink-0 text-rose-400" />
                      <span>{reportsError}</span>
                    </div>
                  )}

                  {reportsLoading && allReports.length === 0 ? (
                    <div className="flex items-center justify-center gap-2 py-10 text-sm text-slate-300">
                      <Loader2 className="h-4 w-4 animate-spin text-indigo-400" />
                      Loading saved reports…
                    </div>
                  ) : allReports.length === 0 ? (
                    <p className="text-sm text-slate-300">
                      No saved research reports found across sessions yet.
                    </p>
                  ) : (
                    <div className="space-y-3">
                      {allReports.map((item) => {
                        const rawTs = item.created_at;
                        const formattedDate =
                          rawTs.length >= 15
                            ? `${rawTs.slice(0, 4)}-${rawTs.slice(4, 6)}-${rawTs.slice(6, 8)} ${rawTs.slice(9, 11)}:${rawTs.slice(11, 13)} UTC`
                            : rawTs || "Unknown date";
                        const modeLabel =
                          item.mode === "deterministic_fallback"
                            ? "Fallback"
                            : item.mode === "lightweight"
                              ? "Lightweight"
                              : "Full Swarm";
                        return (
                          <article
                            key={`${item.session_id}-${item.run_id}`}
                            className="flex flex-col gap-3 rounded-xl border border-[#2A3850] bg-[#111827] p-4 sm:flex-row sm:items-center sm:justify-between"
                          >
                            <div className="min-w-0 flex-1 space-y-1">
                              <p className="truncate text-sm font-medium text-white">
                                {item.question || "(Untitled research run)"}
                              </p>
                              <div className="flex flex-wrap items-center gap-2 text-[11px] text-slate-300">
                                <span>{formattedDate}</span>
                                <span className="text-slate-500">·</span>
                                <span className="font-mono">
                                  Session {item.session_id.slice(0, 8)}…
                                </span>
                                <span className="text-slate-500">·</span>
                                <span className="font-mono">
                                  Run {item.run_id.slice(0, 12)}…
                                </span>
                                <span className="rounded-full border border-[#2A3850] bg-slate-800 px-2 py-0.5 text-[10px] text-slate-200">
                                  {modeLabel}
                                </span>
                                <span className="rounded-full border border-emerald-500/30 bg-emerald-500/10 px-2 py-0.5 text-[10px] capitalize text-emerald-300">
                                  {item.status}
                                </span>
                              </div>
                            </div>
                            <div className="flex shrink-0 items-center gap-2">
                              <button
                                type="button"
                                onClick={() => openSavedReport(item, false)}
                                className="inline-flex items-center gap-1.5 rounded-lg border border-indigo-500/40 bg-indigo-500/15 px-3 py-1.5 text-xs font-medium text-indigo-200 transition hover:bg-indigo-500/25"
                              >
                                Open Report
                              </button>
                              <button
                                type="button"
                                onClick={() => openSavedReport(item, true)}
                                className="inline-flex items-center gap-1.5 rounded-lg border border-[#2A3850] bg-slate-800 px-3 py-1.5 text-xs font-medium text-slate-100 transition hover:bg-slate-700"
                              >
                                <Printer className="h-3.5 w-3.5" />
                                Export PDF
                              </button>
                            </div>
                          </article>
                        );
                      })}
                    </div>
                  )}
                </section>
              </div>
            )
          )}
        </main>
      </div>
    </div>
  );
}
