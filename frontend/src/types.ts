export type IngestionStatus = "ingested" | "failed";

export interface DocumentUploadItem {
  session_id: string;
  document_id: string | null;
  filename: string;
  file_type: string;
  extracted_text_length: number;
  ingestion_status: IngestionStatus;
  error?: string;
}

export interface DocumentUploadResponse {
  session_id: string;
  documents: DocumentUploadItem[];
}

export interface SessionDocumentMeta {
  document_id: string | null;
  filename: string;
  file_type: string;
  extracted_text_length: number;
  ingestion_status: IngestionStatus;
}

export interface CategoryCounts {
  verified_evidence: number;
  unverified_evidence: number;
  analysis: number;
  strategy: number;
  gap: number;
  disputed: number;
  unresolved_signals: number;
}

export interface LatestResearchMeta {
  question: string;
  status: string;
  documents_used?: string[];
  iteration?: number;
  total_tokens_used?: number;
  entries_count?: number;
  signals_count?: number;
  category_counts?: CategoryCounts;
  completed_at?: string;
  error?: string;
}

export interface SessionResponse {
  session_id: string;
  created_at: string;
  updated_at: string;
  uploaded_document_count: number;
  documents: SessionDocumentMeta[];
  research_status: "idle" | "running" | "completed" | "failed" | string;
  latest_research: LatestResearchMeta | null;
}

export interface EntrySource {
  document: string | null;
  section: string | null;
  evidence: string;
  source_match?: "matched" | "unmatched" | "missing";
  page?: number | null;
}

export type EntryCategory =
  | "verified_evidence"
  | "unverified_evidence"
  | "analysis"
  | "strategy"
  | "gap"
  | "other";

export interface ResearchFinding {
  id: string;
  type: string;
  category: EntryCategory;
  content: string;
  status: string;
  confidence: number | null;
  verified: boolean | null;
  source: EntrySource | null;
  supports_entries: string[];
  contradicts_entries: string[];
  addresses_signals: string[];
}

export interface EntryRelationship {
  from_entry_id: string;
  to_entry_id: string;
}

export interface UnresolvedSignal {
  id: string;
  type: string;
  content: string;
  origin_entry: string;
  priority: string;
  status: string;
  addressed_by: string | null;
  iteration_created: number;
}

export interface ResearchRunResponse {
  session_id: string;
  status: string;
  mode?: "lightweight" | "full" | "deterministic_fallback";
  fallback_reason?: string;
  question: string;
  deliverable: string | Record<string, string>;
  documents_used: string[];
  iteration: number;
  total_tokens_used: number;
  entries_count: number;
  signals_count: number;
  findings: ResearchFinding[];
  evidence: ResearchFinding[];
  supporting_relationships: EntryRelationship[];
  contradicting_relationships: EntryRelationship[];
  disputed_entries: ResearchFinding[];
  unresolved_signals: UnresolvedSignal[];
  category_counts: CategoryCounts;
}
