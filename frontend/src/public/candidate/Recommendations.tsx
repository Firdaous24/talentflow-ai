import { useEffect, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { ArrowLeft, Compass, Info, Send } from "lucide-react";
import { AuthApiError } from "../../auth/api";
import { Badge, Skeleton } from "../../components/ui";
import { Notice, useDocumentTitle } from "../shared";
import { applicationsApi } from "../recruiter/api";
import { candidateApi } from "./api";
import type { CoverageReport, RecommendationDetail, RecommendationEntry, Recommendations } from "./api";
import { CoverageView, GapsView } from "./Coverage";
import type { CoverageFilter } from "./Coverage";
import { formatDate, useCandidateError } from "./shared";
import type { Failure } from "./shared";

/**
 * Recommendations: every open, public job post with the documentary coverage of the
 * confirmed CV, ordered by what each leaves uncovered (decided by the API; nothing here
 * reorders it). Each count is a link to its evidence. No score, percentage or "match".
 */
const FILTERS: CoverageFilter[] = ["required", "preferred", "needs_review"];

function EntryCounts({ entry, title }: { entry: RecommendationEntry; title: string }) {
  const { t } = useTranslation();
  const { counts } = entry;
  const parts: { id: CoverageFilter; value: string; label: string }[] = [
    { id: "required", value: `${counts.required_documented}/${counts.required_total}`, label: t("candidate.coverage.required") },
    { id: "preferred", value: `${counts.preferred_documented}/${counts.preferred_total}`, label: t("candidate.coverage.preferred") },
    { id: "needs_review", value: String(counts.needs_review), label: t("candidate.coverage.needsReview") },
  ];
  return (
    <span className="coverage-count recommendation-counts" role="group" aria-label={t("candidate.recommendations.counts", { title })}>
      {parts.map((part, index) => (
        <span key={part.id} className="coverage-count-part">
          {index > 0 && <span aria-hidden="true" className="coverage-sep"> · </span>}
          <Link to={`/account/recommendations/${entry.job_id}?filter=${part.id}`} aria-label={t("candidate.recommendations.open", { title, value: part.value, label: part.label })}>
            <strong>{part.value}</strong> {part.label}
          </Link>
        </span>
      ))}
    </span>
  );
}

function Entry({ entry }: { entry: RecommendationEntry }) {
  const { t, i18n } = useTranslation();
  const title = entry.title || t("candidate.offers.untitled");
  return (
    <li className="recommendation-row" aria-label={title}>
      <div className="recommendation-head">
        <Link to={`/account/recommendations/${entry.job_id}`} className="recommendation-title"><bdi>{title}</bdi></Link>
        {entry.application && <Badge tone="green">{t(`candidate.recommendations.entered.${entry.application}`)}</Badge>}
      </div>
      <span className="subtle">
        <bdi>{entry.organization}</bdi>
        {entry.published_at ? ` · ${t("candidate.recommendations.published", { date: formatDate(entry.published_at, i18n.language) })}` : ""}
      </span>
      <EntryCounts entry={entry} title={title} />
    </li>
  );
}

export function RecommendationsPage() {
  const { t } = useTranslation();
  const toFailure = useCandidateError();
  useDocumentTitle(t("candidate.recommendations.title"));
  const [data, setData] = useState<Recommendations | null>(null);
  const [failure, setFailure] = useState<Failure>(null);

  useEffect(() => {
    let active = true;
    let timer: number | undefined;
    const load = () =>
      candidateApi.recommendations().then((value) => {
        if (!active) return;
        setData(value);
        setFailure(null);
        // Coverages are computed by the worker: check again shortly while some are pending.
        if (value.pending) timer = window.setTimeout(load, 1500);
      }).catch((error) => active && setFailure(toFailure(error)));
    void load();
    return () => {
      active = false;
      window.clearTimeout(timer);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  return (
    <div className="candidate-page">
      <div className="page-heading">
        <div>
          <h2 className="candidate-title">{t("candidate.recommendations.title")}</h2>
          <p>{t("candidate.recommendations.lead")}</p>
        </div>
      </div>
      {failure && <Notice tone={failure.tone}>{failure.text}</Notice>}
      <section className="card account-card recommendations" aria-labelledby="recommendations-heading">
        <h2 id="recommendations-heading"><Compass size={19} aria-hidden="true" />{t("candidate.recommendations.listTitle")}</h2>
        <p className="coverage-notice" role="note"><Info size={16} aria-hidden="true" />{t("candidate.recommendations.notice")}</p>
        {!data ? (
          !failure && <div className="skeleton-stack"><Skeleton width="70%" /><Skeleton width="50%" /></div>
        ) : data.cv_status !== "confirmed" ? (
          <Notice tone="info">
            {t(`candidate.recommendations.${data.cv_status}`)} <Link to="/account/cv">{t("candidate.recommendations.toCv")}</Link>
          </Notice>
        ) : (
          <>
            <p className="subtle">{t("candidate.recommendations.cvState", { number: data.cv_version?.number })}</p>
            {data.newer_version_to_confirm && (
              <Notice tone="info">
                {t("candidate.recommendations.newerVersion")} <Link to="/account/cv">{t("candidate.recommendations.toCv")}</Link>
              </Notice>
            )}
            {data.pending > 0 && <p className="subtle" role="status">{t("candidate.recommendations.pending", { count: data.pending })}</p>}
            {data.groups.length === 0 ? (
              data.pending === 0 && <p>{t("candidate.recommendations.empty")}</p>
            ) : (
              <ol className="recommendation-groups" aria-label={t("candidate.recommendations.list")}>
                {data.groups.map((group) => (
                  <li key={`${group.required_missing}-${group.preferred_missing}-${group.needs_review}`} className={`recommendation-group${group.entries.length > 1 ? " tied" : ""}`}>
                    {group.entries.length > 1 && <p className="recommendation-tie">{t("candidate.recommendations.group")}</p>}
                    <ul>{group.entries.map((entry) => <Entry key={entry.job_id} entry={entry} />)}</ul>
                  </li>
                ))}
              </ol>
            )}
            <p className="subtle">{t("candidate.recommendations.sameView")}</p>
          </>
        )}
      </section>
    </div>
  );
}

function ApplicationCard({ detail, onChange }: { detail: RecommendationDetail; onChange: () => void }) {
  const { t, i18n } = useTranslation();
  const toCandidateFailure = useCandidateError();
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState<string | null>(null);
  const [failure, setFailure] = useState<(Failure & { code?: string }) | null>(null);
  const application = detail.application;

  async function run(action: () => Promise<unknown>, success: string | null) {
    setBusy(true);
    setFailure(null);
    setDone(null);
    try {
      await action();
      setDone(success);
      onChange();
    } catch (error) {
      if (error instanceof AuthApiError && i18n.exists(`applications.errors.${error.code}`)) setFailure({ text: t(`applications.errors.${error.code}`), tone: "warning", code: error.code });
      else setFailure(toCandidateFailure(error));
    } finally {
      setBusy(false);
    }
  }

  const state = application && {
    application: t("candidate.recommendations.applied", { date: formatDate(application.created_at, i18n.language) }),
    discovery: t("candidate.recommendations.added", { date: formatDate(application.created_at, i18n.language) }),
    import: t("candidate.recommendations.claimed", { date: formatDate(application.created_at, i18n.language) }),
  }[application.source];

  return (
    <section className="card account-card" aria-labelledby="recommendation-apply-heading">
      <h2 id="recommendation-apply-heading"><Send size={19} aria-hidden="true" />{t("candidate.recommendations.applyTitle")}</h2>
      {application ? (
        <>
          <p>{state}</p>
          <button type="button" className="button ghost" disabled={busy} onClick={() => void run(() => applicationsApi.withdraw(application.id), t("candidate.recommendations.withdrawn"))}>{t("candidate.recommendations.withdraw")}</button>
        </>
      ) : (
        <>
          <p>{t("candidate.recommendations.applyLead")}</p>
          <button type="button" className="button primary" disabled={busy} onClick={() => void run(() => applicationsApi.apply(detail.job_id), null)}>{t("candidate.recommendations.apply")}</button>
        </>
      )}
      {done && <Notice tone="success">{done}</Notice>}
      {failure && (
        <Notice tone={failure.tone}>
          {failure.text} {failure.code === "consent_required" && <Link to="/account">{t("candidate.recommendations.toOverview")}</Link>}
        </Notice>
      )}
    </section>
  );
}

type DetailState = "loading" | "pending" | "gone" | "cv_missing" | "cv_review_required" | "ready";

export function RecommendationPage() {
  const { t, i18n } = useTranslation();
  const toFailure = useCandidateError();
  const { id = "" } = useParams();
  const [params] = useSearchParams();
  const [detail, setDetail] = useState<RecommendationDetail | null>(null);
  const [state, setState] = useState<DetailState>("loading");
  const [failure, setFailure] = useState<Failure>(null);
  const [reload, setReload] = useState(0);
  useDocumentTitle(detail?.title || t("candidate.recommendations.title"));

  useEffect(() => {
    let active = true;
    let timer: number | undefined;
    const load = () =>
      candidateApi.recommendation(id).then((value) => {
        if (!active) return;
        setDetail(value);
        setState("ready");
      }).catch((error) => {
        if (!active) return;
        if (error instanceof AuthApiError && error.status === 409 && error.code === "coverage_pending") {
          setState("pending");
          timer = window.setTimeout(load, 1500);
        } else if (error instanceof AuthApiError && error.status === 409 && (error.code === "cv_missing" || error.code === "cv_review_required")) {
          setState(error.code);
        } else if (error instanceof AuthApiError && error.status === 404) {
          setDetail(null);
          setState("gone");
        } else {
          setFailure(toFailure(error));
        }
      });
    void load();
    return () => {
      active = false;
      window.clearTimeout(timer);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [id, reload]);

  const requested = params.get("filter") as CoverageFilter | null;
  const initialFilter: CoverageFilter = requested && FILTERS.includes(requested) ? requested : "all";
  const report: CoverageReport | null = detail && {
    target_id: detail.job_id, cv_version: detail.cv_version, counts: detail.counts, comparisons: detail.comparisons,
    technical_evidence: detail.technical_evidence, warnings: detail.warnings, notice: "documentary_coverage_not_competence",
  };

  return (
    <div className="candidate-page">
      <Link to="/account/recommendations" className="back-link"><ArrowLeft size={15} aria-hidden="true" />{t("candidate.recommendations.back")}</Link>
      {failure && <Notice tone={failure.tone}>{failure.text}</Notice>}
      {state === "loading" && !failure && <div className="card account-card skeleton-stack" aria-busy="true"><Skeleton width="50%" height={26} /><Skeleton width="85%" /></div>}
      {state === "pending" && <Notice tone="info">{t("candidate.recommendations.pendingDetail")}</Notice>}
      {state === "gone" && <Notice tone="info">{t("candidate.recommendations.gone")}</Notice>}
      {(state === "cv_missing" || state === "cv_review_required") && (
        <Notice tone="info">
          {t(`candidate.blocked.${state}`)} <Link to="/account/cv">{t("candidate.blocked.toCv")}</Link>
        </Notice>
      )}
      {detail && report && state === "ready" && (
        <>
          <div className="page-heading">
            <div>
              <h2 className="candidate-title"><bdi>{detail.title || t("candidate.offers.untitled")}</bdi></h2>
              <p>
                <bdi>{detail.organization}</bdi>
                {detail.published_at ? ` · ${t("candidate.recommendations.published", { date: formatDate(detail.published_at, i18n.language) })}` : ""}
              </p>
            </div>
          </div>
          <details className="card account-card offer-source">
            <summary>{t("candidate.recommendations.source")}</summary>
            <pre dir="auto">{detail.source_text}</pre>
          </details>
          <CoverageView key={`${detail.job_id}-${initialFilter}`} report={report} source={detail.source_text} initialFilter={initialFilter} />
          <GapsView gaps={detail.gaps} />
          <ApplicationCard detail={detail} onChange={() => setReload((value) => value + 1)} />
        </>
      )}
    </div>
  );
}
