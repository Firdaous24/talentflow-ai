import { useEffect, useId, useState } from "react";
import { useTranslation } from "react-i18next";
import { Check, CircleDashed, CircleHelp, Download, FileText, Network, X } from "lucide-react";
import { downloadFile } from "../../auth/api";
import { Badge, StatusPill } from "../../components/ui";
import { Notice } from "../shared";
import { formatDate } from "../candidate/shared";
import type { Failure } from "../candidate/shared";
import { recruiterApi } from "./api";
import type { Report, WorkflowRun } from "./api";
import { useRecruiterError } from "./errors";

/** PDF evidence report: requested here, rendered by the worker, anonymous unless the identity was revealed first. */
export function ReportPanel({ org, matchId }: { org: string; matchId: string }) {
  const { t, i18n } = useTranslation();
  const toFailure = useRecruiterError();
  const [reports, setReports] = useState<Report[] | null>(null);
  const [failure, setFailure] = useState<Failure>(null);
  const [busy, setBusy] = useState(false);
  const api = recruiterApi(org);
  const waiting = reports?.some((report) => report.status === "queued" || report.status === "rendering") ?? false;

  useEffect(() => {
    let active = true;
    let timer: number | undefined;
    const load = () => api.reports(matchId).then((value) => {
      if (!active) return;
      setReports(value);
      // The worker renders the PDF: check again shortly while one is waiting.
      if (value.some((report) => report.status === "queued" || report.status === "rendering")) timer = window.setTimeout(load, 1500);
    }).catch((error) => active && setFailure(toFailure(error)));
    void load();
    return () => {
      active = false;
      window.clearTimeout(timer);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [org, matchId, busy]);

  async function request() {
    setFailure(null);
    setBusy(true);
    try {
      await api.requestReport(matchId, i18n.language.startsWith("en") ? "en" : "fr");
    } catch (error) {
      setFailure(toFailure(error));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="evidence-tool" role="group" aria-labelledby={`report-${matchId}`}>
      <h4 id={`report-${matchId}`}><FileText size={16} aria-hidden="true" />{t("recruiter.report.title")}</h4>
      <p className="subtle">{t("recruiter.report.lead")}</p>
      <button type="button" className="button secondary" disabled={busy || waiting} onClick={() => void request()}>{t("recruiter.report.request")}</button>
      {failure && <Notice tone={failure.tone}>{failure.text}</Notice>}
      {reports && reports.length > 0 && (
        <ul className="report-list" aria-label={t("recruiter.report.list")}>
          {reports.map((report) => (
            <li key={report.id}>
              <span>{formatDate(report.created_at, i18n.language)} · {report.locale.toUpperCase()} · {report.include_identity ? t("recruiter.report.named") : t("recruiter.report.anonymous")}</span>
              {report.status === "ready" ? (
                <button type="button" className="button ghost small" onClick={() => void downloadFile(api.reportUrl(report.id), `talentflow-report-${report.id}.pdf`).catch((error) => setFailure(toFailure(error)))}>
                  <Download size={14} aria-hidden="true" />{t("recruiter.report.download", { pages: report.page_count ?? 1 })}
                </button>
              ) : report.status === "failed" ? (
                <Badge tone="neutral">{t(`recruiter.report.failed.${report.error_code === "match_changed" ? "match_changed" : "other"}`)}</Badge>
              ) : (
                <span role="status" className="subtle">{t("recruiter.report.rendering")}</span>
              )}
              <span className="subtle">{t("recruiter.report.expires", { date: formatDate(report.expires_at, i18n.language) })}</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

const STEP_ICON = { completed: Check, waiting_for_review: CircleHelp, pending: CircleDashed, failed: X, cancelled: X };

/** The demo's seven-node LangGraph, run on this match and persisted: it pauses for an explicit, recorded acknowledgment. */
export function WorkflowPanel({ org, matchId }: { org: string; matchId: string }) {
  const { t, i18n } = useTranslation();
  const toFailure = useRecruiterError();
  const checkId = useId();
  const [run, setRun] = useState<WorkflowRun | null | undefined>(undefined);
  const [failure, setFailure] = useState<Failure>(null);
  const [checked, setChecked] = useState(false);
  const [busy, setBusy] = useState(false);
  const api = recruiterApi(org);

  useEffect(() => {
    let active = true;
    api.workflow(matchId).then((value) => active && setRun(value.run)).catch((error) => active && setFailure(toFailure(error)));
    return () => {
      active = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [org, matchId]);

  async function act(action: () => Promise<WorkflowRun>) {
    setFailure(null);
    setBusy(true);
    try {
      setRun(await action());
      setChecked(false);
    } catch (error) {
      setFailure(toFailure(error));
      api.workflow(matchId).then((value) => setRun(value.run)).catch(() => undefined);
    } finally {
      setBusy(false);
    }
  }

  const waiting = run?.status === "waiting_for_review";
  return (
    <div className="evidence-tool" role="group" aria-labelledby={`workflow-${matchId}`}>
      <h4 id={`workflow-${matchId}`}><Network size={16} aria-hidden="true" />{t("recruiter.workflow.title")}</h4>
      <p className="subtle">{t("recruiter.workflow.lead")}</p>
      {run && (
        <>
          <p className="version-main">
            <StatusPill status={run.status === "completed" ? "documented" : waiting ? "needs_review" : "neutral"}>{t(`recruiter.workflow.status.${run.status}`)}</StatusPill>
          </p>
          <ol className="workflow-steps" aria-label={t("recruiter.workflow.steps")}>
            {run.steps.map((step) => {
              const Icon = STEP_ICON[step.status];
              return (
                <li key={step.node} className={`workflow-step ${step.status}`}>
                  <Icon size={14} aria-hidden="true" />
                  <span>{t(`recruiter.workflow.nodes.${step.node}`)}</span>
                  <span className="visually-hidden"> · </span>
                  <span className="subtle">{t(`recruiter.workflow.stepStatus.${step.status}`)}</span>
                </li>
              );
            })}
          </ol>
          {run.status === "completed" && run.acknowledged_at && (
            <p className="subtle">{t("recruiter.workflow.acknowledged", { date: formatDate(run.acknowledged_at, i18n.language), actor: run.acknowledged_by_email ?? t("recruiter.pipeline.deletedAccount") })}</p>
          )}
          {run.errors.map((error) => (
            <Notice key={error.code} tone="warning">{i18n.exists(`recruiter.workflow.errors.${error.code}`) ? t(`recruiter.workflow.errors.${error.code}`) : t("recruiter.workflow.errors.generic")}</Notice>
          ))}
        </>
      )}
      {waiting ? (
        <div className="workflow-ack">
          <label className="check" htmlFor={checkId}>
            <input id={checkId} type="checkbox" checked={checked} onChange={(event) => setChecked(event.target.checked)} />
            <span>{t("recruiter.workflow.ackLabel")}</span>
          </label>
          <div className="criteria-actions">
            <button type="button" className="button primary" disabled={!checked || busy} onClick={() => void act(() => api.acknowledgeWorkflow(matchId))}>{t("recruiter.workflow.acknowledge")}</button>
            <button type="button" className="button ghost" disabled={busy} onClick={() => void act(() => api.cancelWorkflow(matchId))}>{t("recruiter.workflow.cancel")}</button>
          </div>
          <p className="subtle">{t("recruiter.workflow.persisted")}</p>
        </div>
      ) : (
        run !== undefined && <button type="button" className="button secondary" disabled={busy} onClick={() => void act(() => api.startWorkflow(matchId))}>{run ? t("recruiter.workflow.restart") : t("recruiter.workflow.start")}</button>
      )}
      {failure && <Notice tone={failure.tone}>{failure.text}</Notice>}
    </div>
  );
}
