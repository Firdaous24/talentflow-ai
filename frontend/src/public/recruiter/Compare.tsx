import { useEffect, useId, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { ArrowLeft, Info, Minus } from "lucide-react";
import { Badge, Skeleton, StatusPill } from "../../components/ui";
import { Notice, useDocumentTitle } from "../shared";
import { CvSide, JobSide } from "../candidate/Coverage";
import type { Failure } from "../candidate/shared";
import { recruiterApi } from "./api";
import type { CompareCell, OrgJobDetail, RankingEntry, TwoCandidateComparison } from "./api";
import { JobTabs } from "./Pipeline";
import { useRecruiterError } from "./errors";
import "./recruiter.css";

/**
 * Two candidates side by side on the same criteria. No winner, no highlighting of
 * whoever documents more, no colour other than the neutral statuses: the recruiter
 * reads both columns. Candidates are listed by alias, never in ranking order.
 */

function Cell({ cell, label, alias }: { cell: CompareCell; label: string; alias: string }) {
  const { t } = useTranslation();
  return (
    <div className="compare-cell" role="group" aria-label={label}>
      <span className="compare-cell-alias" aria-hidden="true">{alias}</span>
      <StatusPill status={cell.status}>{t(`candidate.coverage.status.${cell.status}`)}</StatusPill>
      {cell.candidate_evidence.length ? (
        cell.candidate_evidence.map((evidence, index) => <CvSide key={index} evidence={evidence} />)
      ) : (
        <div className="evidence-absent"><Minus size={16} aria-hidden="true" /><p className="comparison-empty-evidence">{t("recruiter.evidence.noCvEvidence")}</p></div>
      )}
    </div>
  );
}

export function ComparePage({ org }: { org: string | null }) {
  const { t } = useTranslation();
  const toFailure = useRecruiterError();
  const { id = "" } = useParams();
  const [params, setParams] = useSearchParams();
  const firstId = useId();
  const secondId = useId();
  const [job, setJob] = useState<OrgJobDetail | null>(null);
  const [entries, setEntries] = useState<RankingEntry[] | null>(null);
  const [result, setResult] = useState<TwoCandidateComparison | null>(null);
  const [failure, setFailure] = useState<Failure>(null);
  const a = params.get("a") ?? "";
  const b = params.get("b") ?? "";
  useDocumentTitle(t("recruiter.compare.title"));

  useEffect(() => {
    if (!org) return;
    let active = true;
    const api = recruiterApi(org);
    api.job(id).then((value) => active && setJob(value)).catch((error) => active && setFailure(toFailure(error)));
    api.ranking(id).then((value) => {
      // Listed by alias: the selector must not replay the ranking order.
      if (active) setEntries(value.groups.flatMap((group) => group.entries).sort((left, right) => left.alias - right.alias));
    }).catch((error) => active && setFailure(toFailure(error)));
    return () => {
      active = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [org, id]);

  useEffect(() => {
    if (!org || !a || !b || a === b) {
      setResult(null);
      return;
    }
    let active = true;
    setFailure(null);
    recruiterApi(org).compare(id, a, b).then((value) => active && setResult(value)).catch((error) => active && setFailure(toFailure(error)));
    return () => {
      active = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [org, id, a, b]);

  if (!org) return <Notice tone="info">{t("recruiter.noOrg")}</Notice>;
  const alias = (value: number) => t("recruiter.ranking.alias", { alias: value });
  const choose = (key: "a" | "b", value: string) => {
    const next = new URLSearchParams(params);
    if (value) next.set(key, value);
    else next.delete(key);
    setParams(next, { replace: true });
  };

  return (
    <div className="candidate-page">
      <Link to="/account/jobs" className="back-link"><ArrowLeft size={15} aria-hidden="true" />{t("recruiter.jobs.back")}</Link>
      <div className="page-heading">
        <div>
          <h2 className="candidate-title"><bdi>{job?.title || t("recruiter.jobs.untitled")}</bdi></h2>
          <p>{t("recruiter.compare.lead")}</p>
        </div>
      </div>
      <JobTabs jobId={id} />
      <div className="ranking-notice" role="note">
        <Info size={16} aria-hidden="true" />
        <div>
          <strong>{t("recruiter.compare.notice")}</strong>
          <span>{t("recruiter.ranking.notice")}</span>
        </div>
      </div>
      <section className="card account-card" aria-labelledby="compare-pick-heading">
        <h3 id="compare-pick-heading">{t("recruiter.compare.pick")}</h3>
        {entries === null ? (
          !failure && <Skeleton width="50%" />
        ) : entries.length < 2 ? (
          <p>{t("recruiter.compare.notEnough")}</p>
        ) : (
          <div className="compare-pick">
            <div className="auth-field">
              <label htmlFor={firstId}>{t("recruiter.compare.first")}</label>
              <select id={firstId} value={a} onChange={(event) => choose("a", event.target.value)}>
                <option value="">{t("recruiter.compare.choose")}</option>
                {entries.map((entry) => <option key={entry.match_id} value={entry.match_id} disabled={entry.match_id === b}>{alias(entry.alias)}</option>)}
              </select>
            </div>
            <div className="auth-field">
              <label htmlFor={secondId}>{t("recruiter.compare.second")}</label>
              <select id={secondId} value={b} onChange={(event) => choose("b", event.target.value)}>
                <option value="">{t("recruiter.compare.choose")}</option>
                {entries.map((entry) => <option key={entry.match_id} value={entry.match_id} disabled={entry.match_id === a}>{alias(entry.alias)}</option>)}
              </select>
            </div>
          </div>
        )}
      </section>
      {failure && <Notice tone={failure.tone}>{failure.text}</Notice>}
      {result && (
        <section className="card account-card compare" aria-labelledby="compare-heading">
          <h3 id="compare-heading">{t("recruiter.compare.heading", { a: alias(result.a.alias), b: alias(result.b.alias) })}</h3>
          <table className="compare-table">
            <caption className="visually-hidden">{t("recruiter.compare.caption")}</caption>
            <thead>
              <tr>
                <th scope="col">{t("recruiter.compare.criterion")}</th>
                <th scope="col">{alias(result.a.alias)}</th>
                <th scope="col">{alias(result.b.alias)}</th>
              </tr>
            </thead>
            <tbody>
              {result.rows.map((row) => (
                <tr key={row.requirement_id}>
                  <th scope="row">
                    <span className="compare-criterion"><bdi>{row.requirement_text}</bdi></span>
                    <span className="compare-tags">
                      <Badge tone="neutral">{t(`candidate.offer.classifications.${row.classification}`)}</Badge>
                      {row.origin === "technical_environment" && <Badge tone="neutral">{t("recruiter.compare.environment")}</Badge>}
                    </span>
                    {row.job_evidence.map((evidence, index) => <JobSide key={index} evidence={evidence} source={result.job_source_text} />)}
                  </th>
                  <td><Cell cell={row.a} alias={alias(result.a.alias)} label={t("recruiter.compare.cellLabel", { alias: alias(result.a.alias), criterion: row.requirement_text })} /></td>
                  <td><Cell cell={row.b} alias={alias(result.b.alias)} label={t("recruiter.compare.cellLabel", { alias: alias(result.b.alias), criterion: row.requirement_text })} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      )}
    </div>
  );
}
