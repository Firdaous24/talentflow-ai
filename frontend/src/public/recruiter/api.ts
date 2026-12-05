import { call } from "../../auth/api";
import type { QualificationProfile, RequirementComparison, ReviewedRequirement, TechnicalEvidence } from "../../jobTypes";
import type { ExtractionWarning, TargetDetail } from "../candidate/api";

/** Recruiter space (/api/v2/orgs/{id}/…). Ranking and match payloads are anonymous unless a reveal was made. */
export type JobStatus = "draft" | "open" | "closed";
export type Visibility = "private" | "public";
export type RevealReason = "interview_scheduled" | "reference_check" | "candidate_request" | "other";
/** How a profile entered an offer: imported, applied, or added from discovery (phase 10). */
export type MatchSource = "import" | "application" | "discovery";
export interface OrgJobSummary { id: string; title: string | null; created_at: string; status: JobStatus; visibility: Visibility; requirement_count: number; criteria_confirmed_at: string | null; ranked: number; pending: number; to_review: number }
export interface OrgJobDetail extends TargetDetail { status: JobStatus; visibility: Visibility }
export interface ImportBatch {
  id: string;
  job_id: string;
  file_count: number;
  uploaded: number;
  attested_at: string;
  attestation_version: string;
  created_at: string;
  expires_at: string;
  progress: { queued: number; parsing: number; parsed: number; failed: number; duplicate: number };
  failures: { position: number; status: "failed" | "duplicate"; error_code: string | null }[];
}
export interface ReviewItem { profile_id: string; batch_id: string; position: number; page_count: number; qualifications: QualificationProfile; warnings: string[]; warning_details?: ExtractionWarning[]; expires_at: string }
export interface Counts { required_documented: number; required_total: number; preferred_documented: number; preferred_total: number; needs_review: number }
export interface RankingEntry { match_id: string; alias: number; source: MatchSource; counts: Counts; identity_revealed: boolean }
export interface RankingGroup { required_documented: number; preferred_documented: number; needs_review: number; tie_order: "arrival_not_meaningful"; entries: RankingEntry[] }
export interface Ranking { job_id: string; notice: string; sort_key: string; groups: RankingGroup[]; pending: number; to_review: number }
export interface Identity { full_name: string | null; email: string | null; phone: string | null; linkedin_url: string | null; github_url: string | null }
export interface MatchDetail {
  match_id: string;
  job_id: string;
  alias: number;
  source: MatchSource;
  counts: Counts;
  comparisons: RequirementComparison[];
  technical_evidence: TechnicalEvidence[];
  job_source_text: string;
  imported_profile_id: string | null;
  identity_revealed_at: string | null;
  reveal_reason: RevealReason | null;
  identity: Identity | null;
}

export function recruiterApi(org: string) {
  const base = `/api/v2/orgs/${org}`;
  return {
    jobs: () => call<OrgJobSummary[]>("GET", `${base}/jobs`),
    job: (id: string) => call<OrgJobDetail>("GET", `${base}/jobs/${id}`),
    createJob: (text: string) => call<OrgJobDetail>("POST", `${base}/jobs`, { text }),
    updateJob: (id: string, patch: { status?: JobStatus; visibility?: Visibility }) => call<OrgJobDetail>("PATCH", `${base}/jobs/${id}`, patch),
    deleteJob: (id: string) => call<null>("DELETE", `${base}/jobs/${id}`),
    saveRequirements: (id: string, requirements: ReviewedRequirement[]) => call<OrgJobDetail>("PUT", `${base}/jobs/${id}/requirements`, { requirements }),
    confirmRequirements: (id: string) => call<OrgJobDetail>("POST", `${base}/jobs/${id}/confirm`),
    imports: (job: string) => call<ImportBatch[]>("GET", `${base}/jobs/${job}/imports`),
    createImport: (job: string, fileCount: number) => call<ImportBatch>("POST", `${base}/jobs/${job}/imports`, { attestation: true, file_count: fileCount }),
    uploadFile(batch: string, file: File) {
      const form = new FormData();
      form.append("file", file);
      return call<{ position: number; status: string }>("POST", `${base}/imports/${batch}/files`, form);
    },
    reviewQueue: (job: string) => call<ReviewItem[]>("GET", `${base}/jobs/${job}/review-queue`),
    confirmProfile: (profile: string) => call<RankingEntry>("POST", `${base}/profiles/${profile}/confirm`, { warnings_acknowledged: true }),
    deleteProfile: (profile: string) => call<null>("DELETE", `${base}/profiles/${profile}`),
    invitation: (profile: string) => call<{ url: string; expires_at: string }>("POST", `${base}/profiles/${profile}/invitation`),
    ranking: (job: string) => call<Ranking>("GET", `${base}/jobs/${job}/ranking`),
    match: (id: string) => call<MatchDetail>("GET", `${base}/matches/${id}`),
    reveal: (id: string, reason: RevealReason, note: string) => call<MatchDetail>("POST", `${base}/matches/${id}/reveal`, { reason, note }),
    // Phase 9: pipeline, comparison of two candidates, PDF reports, guided LangGraph review.
    stages: () => call<Stage[]>("GET", `${base}/pipeline-stages`),
    createStage: (name: string) => call<Stage>("POST", `${base}/pipeline-stages`, { name }),
    updateStage: (id: string, patch: { name?: string; position?: number }) => call<Stage>("PATCH", `${base}/pipeline-stages/${id}`, patch),
    deleteStage: (id: string) => call<null>("DELETE", `${base}/pipeline-stages/${id}`),
    pipeline: (job: string) => call<Pipeline>("GET", `${base}/jobs/${job}/pipeline`),
    move: (match: string, fromStage: string, toStage: string) => call<MoveResult>("PATCH", `${base}/matches/${match}/stage`, { from_stage_id: fromStage, to_stage_id: toStage }),
    history: (match: string) => call<MatchHistory>("GET", `${base}/matches/${match}/history`),
    compare: (job: string, a: string, b: string) => call<TwoCandidateComparison>("GET", `${base}/jobs/${job}/compare?a=${encodeURIComponent(a)}&b=${encodeURIComponent(b)}`),
    requestReport: (match: string, locale: "fr" | "en") => call<Report>("POST", `${base}/matches/${match}/reports`, { locale }),
    reports: (match: string) => call<Report[]>("GET", `${base}/matches/${match}/reports`),
    report: (id: string) => call<Report>("GET", `${base}/reports/${id}`),
    reportUrl: (id: string) => `${base}/reports/${id}/pdf`,
    workflow: (match: string) => call<{ run: WorkflowRun | null }>("GET", `${base}/matches/${match}/workflow`),
    startWorkflow: (match: string) => call<WorkflowRun>("POST", `${base}/matches/${match}/workflow`),
    acknowledgeWorkflow: (match: string) => call<WorkflowRun>("POST", `${base}/matches/${match}/workflow/resume`, { acknowledged: true }),
    cancelWorkflow: (match: string) => call<WorkflowRun>("POST", `${base}/matches/${match}/workflow/cancel`),
    // Phase 10: anonymous discovery of opt-in candidates for an open, public offer.
    discovery: (job: string) => call<Discovery>("GET", `${base}/jobs/${job}/discovery`),
    discovered: (coverage: string) => call<DiscoveryDetail>("GET", `${base}/discovery/${coverage}`),
    addDiscovered: (coverage: string) => call<{ match_id: string; alias: number; source: "discovery" }>("POST", `${base}/discovery/${coverage}/add`),
  };
}

export type StageKey = "new" | "shortlisted" | "interview" | "decision";
export interface Stage { id: string; key: StageKey | null; name: string | null; position: number; match_count: number }
export interface PipelineCard { match_id: string; alias: number; source: MatchSource; status: "pending" | "current"; counts: Counts | null; identity_revealed: boolean; stage_changed_at: string }
export interface Pipeline { job_id: string; notice: string; card_order: string; columns: { stage: Stage; cards: PipelineCard[] }[] }
export interface StageLabel { key: StageKey | null; name: string | null }
export interface PipelineEvent { id: string; at: string; actor_email: string | null; from_stage: StageLabel; to_stage: StageLabel }
export interface MoveResult { card: PipelineCard; event: PipelineEvent }
export interface MatchHistory { match_id: string; entered_at: string; events: PipelineEvent[] }
export interface CompareSide { match_id: string; alias: number; source: MatchSource; counts: Counts; identity_revealed: boolean }
export interface CompareCell { status: RequirementComparison["status"]; candidate_evidence: RequirementComparison["candidate_evidence"] }
export interface CompareRow {
  requirement_id: string;
  requirement_text: string;
  category: RequirementComparison["category"];
  classification: RequirementComparison["classification"];
  origin: RequirementComparison["origin"];
  job_evidence: RequirementComparison["job_evidence"];
  a: CompareCell;
  b: CompareCell;
}
export interface TwoCandidateComparison { job_id: string; notice: string; a: CompareSide; b: CompareSide; rows: CompareRow[]; job_source_text: string }
export interface Report { id: string; match_id: string; status: "queued" | "rendering" | "ready" | "failed"; locale: "fr" | "en"; include_identity: boolean; page_count: number | null; error_code: string | null; created_at: string; completed_at: string | null; expires_at: string }
export type WorkflowStatus = "waiting_for_review" | "completed" | "blocked" | "failed" | "cancelled" | "stale";
export interface WorkflowRun {
  id: string;
  match_id: string;
  status: WorkflowStatus;
  current_node: string | null;
  human_review_status: string;
  steps: { node: string; status: "completed" | "pending" | "waiting_for_review" | "failed" | "cancelled" }[];
  errors: { code: string; node: string | null }[];
  started_at: string;
  updated_at: string;
  acknowledged_at: string | null;
  acknowledged_by_email: string | null;
}

export interface DiscoveryEntry { coverage_id: string; alias: number; counts: Counts }
export interface DiscoveryGroup { required_documented: number; preferred_documented: number; needs_review: number; tie_order: "arrival_not_meaningful"; entries: DiscoveryEntry[] }
export interface Discovery { job_id: string; notice: string; sort_key: string; scope: "opt_in_candidates_anonymous"; groups: DiscoveryGroup[]; pending: number }
export interface DiscoveryDetail { coverage_id: string; job_id: string; alias: number; counts: Counts; comparisons: RequirementComparison[]; technical_evidence: TechnicalEvidence[]; job_source_text: string }

export interface PublicJob { id: string; title: string | null; organization: string; requirement_count: number; applied: boolean }
export interface Application { id: string; job_id: string; job_title: string | null; organization: string; created_at: string; visible_to_recruiters: boolean; source: MatchSource }

export const applicationsApi = {
  publicJobs: () => call<PublicJob[]>("GET", "/api/v2/me/public-jobs"),
  list: () => call<Application[]>("GET", "/api/v2/me/applications"),
  apply: (jobId: string) => call<Application>("POST", "/api/v2/me/applications", { job_id: jobId }),
  withdraw: (id: string) => call<null>("DELETE", `/api/v2/me/applications/${id}`),
  inspectClaim: (token: string) => call<{ organization: string; job_title: string | null; expires_at: string }>("POST", "/api/v2/claims/inspect", { token }),
  deleteByClaim: (token: string) => call<null>("POST", "/api/v2/claims/delete", { token }),
  acceptClaim: (token: string) => call<null>("POST", "/api/v2/claims/accept", { token }),
};
