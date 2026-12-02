import { useEffect, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { ArrowLeft, Info, Telescope, UserRoundPlus, X } from "lucide-react";
import { Skeleton } from "../../components/ui";
import { Notice, useDocumentTitle } from "../shared";
import { Criterion } from "../candidate/Coverage";
import type { Failure } from "../candidate/shared";
import { AuthApiError } from "../../auth/api";
import { recruiterApi } from "./api";
import type { Counts, Discovery, DiscoveryDetail, DiscoveryEntry, OrgJobDetail } from "./api";
import { useRecruiterError } from "./errors";
import { JobTabs } from "./Pipeline";
import "./recruiter.css";

/**
 * Discovery for one open, public job post: registered candidates who turned on
 * "visible to recruiters", anonymous (« Profil D-n »), in the ranking's order, decided
 * by the API. Withdrawing the consent removes a profile at once. Adding one to the
 * pipeline is an explicit action, one profile at a time; nothing is ever automatic.
 */
type Filter = "all" | "required" | "preferred" | "needs_review";

function CountButtons({ counts, alias, onOpen }: { counts: Counts; alias: number; onOpen: (filter: Filter) => void }) {
  const { t } = useTranslation();
  const parts: { id: Filter; value: string; label: string }[] = [
    { id: "required", value: `${counts.required_documented}/${counts.required_total}`, label: t("recruiter.ranking.required") },
    { id: "preferred", value: `${counts.preferred_documented}/${counts.preferred_total}`, label: t("recruiter.ranking.preferred") },
    { id: "needs_review", value: String(counts.needs_review), label: t("recruiter.ranking.needsReview") },
  ];
  return (
    <span className="coverage-count ranking-counts" role="group" aria-label={t("recruiter.discovery.alias", { alias })}>
      {parts.map((part, index) => (
        <span key={part.id} className="coverage-count-part">
          {index > 0 && <span aria-hidden="true" className="coverage-sep"> · </span>}
          <button type="button" aria-label={t("recruiter.ranking.open", { value: part.value, label: part.label })} onClick={() => onOpen(part.id)}>
            <strong>{part.value}</strong> {part.label}
          </button>
        </span>
      ))}
    </span>
  );
}

function Evidence({ org, entry, filter, setFilter, onClose, onAdded }: { org: string; entry: DiscoveryEntry; filter: Filter; setFilter: (filter: Filter) => void; onClose: () => void; onAdded: (match: number) => void }) {
  const { t } = useTranslation();
  const toFailure = useRecruiterError();
  const [detail, setDetail] = useState<DiscoveryDetail | null>(null);
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<Failure>(null);
  const heading = useRef<HTMLHeadingElement>(null);

  useEffect(() => {
    let active = true;
    recruiterApi(org).discovered(entry.coverage_id).then((value) => {
      if (!active) return;
      setDetail(value);
      requestAnimationFrame(() => heading.current?.focus());
    }).catch((error) => active && setFailure(toFailure(error)));
    return () => {
      active = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [org, entry.coverage_id]);

  async function add() {
    setBusy(true);
    setFailure(null);
    try {
      onAdded((await recruiterApi(org).addDiscovered(entry.coverage_id)).alias);
    } catch (error) {
      setFailure(toFailure(error));
      setBusy(false);
    }
  }

  const counted = detail?.comparisons.filter((item) => item.origin === "qualification") ?? [];
  const shown = counted.filter((item) => filter === "all" || (filter === "needs_review" ? item.status === "needs_review" : item.classification === filter));
  return (
    <section className="card account-card evidence-panel" aria-labelledby="discovery-evidence-heading">
      <div className="evidence-panel-head">
        <h3 id="discovery-evidence-heading" ref={heading} tabIndex={-1}>{t("recruiter.discovery.evidenceTitle", { alias: entry.alias })}</h3>
        <button type="button" className="icon-button" aria-label={t("recruiter.evidence.close")} onClick={onClose}><X size={17} aria-hidden="true" /></button>
      </div>
      {failure && <Notice tone={failure.tone}>{failure.text}</Notice>}
      {!detail ? (
        !failure && <div className="skeleton-stack"><Skeleton width="60%" /><Skeleton width="85%" /></div>
      ) : (
        <>
          <CountButtons counts={detail.counts} alias={detail.alias} onOpen={setFilter} />
          {filter !== "all" && (
            <p className="subtle" role="status">
              {t("recruiter.evidence.filtered", { count: shown.length })} ·{" "}
              <button type="button" className="link-button" onClick={() => setFilter("all")}>{t("recruiter.evidence.showAll")}</button>
            </p>
          )}
          <div className="coverage-list">
            {shown.map((item) => <Criterion key={item.requirement_id} item={item} source={detail.job_source_text} cvLabel={t("recruiter.evidence.cvSide")} emptyLabel={t("recruiter.evidence.noCvEvidence")} />)}
          </div>
          <div className="discovery-add" role="group" aria-labelledby="discovery-add-heading">
            <h4 id="discovery-add-heading"><UserRoundPlus size={16} aria-hidden="true" />{t("recruiter.discovery.addTitle")}</h4>
            <p className="subtle">{t("recruiter.discovery.addLead")}</p>
            <button type="button" className="button primary" disabled={busy} onClick={() => void add()}>{t("recruiter.discovery.add")}</button>
          </div>
        </>
      )}
    </section>
  );
}

export function DiscoverPage({ org }: { org: string | null }) {
  const { t } = useTranslation();
  const toFailure = useRecruiterError();
  const { id = "" } = useParams();
  const [job, setJob] = useState<OrgJobDetail | null>(null);
  const [data, setData] = useState<Discovery | null>(null);
  const [notPublic, setNotPublic] = useState(false);
  const [failure, setFailure] = useState<Failure>(null);
  const [open, setOpen] = useState<{ entry: DiscoveryEntry; filter: Filter } | null>(null);
  const [added, setAdded] = useState<{ alias: number; match: number } | null>(null);
  const [reload, setReload] = useState(0);
  useDocumentTitle(job?.title || t("recruiter.discovery.title"));

  useEffect(() => {
    if (!org) return;
    let active = true;
    recruiterApi(org).job(id).then((value) => active && setJob(value)).catch((error) => active && setFailure(toFailure(error)));
    return () => {
      active = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [org, id]);

  useEffect(() => {
    if (!org) return;
    let active = true;
    let timer: number | undefined;
    const load = () =>
      recruiterApi(org).discovery(id).then((value) => {
        if (!active) return;
        setData(value);
        setNotPublic(false);
        // Coverages are computed by the worker: check again shortly while some are pending.
        if (value.pending) timer = window.setTimeout(load, 1500);
      }).catch((error) => {
        if (!active) return;
        if (error instanceof AuthApiError && error.code === "offer_not_public") setNotPublic(true);
        else setFailure(toFailure(error));
      });
    void load();
    return () => {
      active = false;
      window.clearTimeout(timer);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [org, id, reload]);

  if (!org) return <Notice tone="info">{t("recruiter.noOrg")}</Notice>;

  return (
    <div className="candidate-page">
      <Link to="/account/jobs" className="back-link"><ArrowLeft size={15} aria-hidden="true" />{t("recruiter.jobs.back")}</Link>
      <div className="page-heading">
        <div><h2 className="candidate-title"><bdi>{job ? job.title || t("recruiter.jobs.untitled") : t("recruiter.discovery.title")}</bdi></h2></div>
      </div>
      <JobTabs jobId={id} />
      {failure && <Notice tone={failure.tone}>{failure.text}</Notice>}
      <section className="card account-card ranking discovery" aria-labelledby="discovery-heading">
        <h2 id="discovery-heading"><Telescope size={19} aria-hidden="true" />{t("recruiter.discovery.title")}</h2>
        <p className="subtle">{t("recruiter.discovery.lead")}</p>
        <p className="coverage-notice" role="note"><Info size={16} aria-hidden="true" />{t("recruiter.discovery.scope")}</p>
        <p className="subtle">{t("recruiter.ranking.sortKey")}</p>
        {added && (
          <Notice tone="success">
            {t("recruiter.discovery.added", { alias: added.alias, match: added.match })} <Link to={`/account/jobs/${id}/pipeline`}>{t("recruiter.discovery.toPipeline")}</Link>
          </Notice>
        )}
        {notPublic ? (
          <Notice tone="info">{t("recruiter.discovery.notPublic")}</Notice>
        ) : !data ? (
          !failure && <Skeleton width="70%" />
        ) : (
          <>
            {data.pending > 0 && <p className="subtle" role="status">{t("recruiter.discovery.pending", { count: data.pending })}</p>}
            {data.groups.length === 0 ? (
              <p>{t("recruiter.discovery.empty")}</p>
            ) : (
              <ol className="ranking-groups" aria-label={t("recruiter.discovery.list")}>
                {data.groups.map((group) => (
                  <li key={`${group.required_documented}-${group.preferred_documented}-${group.needs_review}`} className="ranking-group">
                    {group.entries.length > 1 && <p className="ranking-tie">{t("recruiter.ranking.group")}</p>}
                    <ul>
                      {group.entries.map((entry) => (
                        <li key={entry.coverage_id} className="ranking-row">
                          <span className="ranking-alias">{t("recruiter.discovery.alias", { alias: entry.alias })}</span>
                          <CountButtons counts={entry.counts} alias={entry.alias} onOpen={(filter) => setOpen({ entry, filter })} />
                        </li>
                      ))}
                    </ul>
                  </li>
                ))}
              </ol>
            )}
          </>
        )}
        <div className="ranking-notice" role="note">
          <Info size={16} aria-hidden="true" />
          <div>
            <strong>{t("recruiter.ranking.notice")}</strong>
            <span>{t("recruiter.discovery.noAction")}</span>
          </div>
        </div>
        {open && (
          <Evidence
            key={open.entry.coverage_id}
            org={org}
            entry={open.entry}
            filter={open.filter}
            setFilter={(filter) => setOpen({ ...open, filter })}
            onClose={() => setOpen(null)}
            onAdded={(match) => {
              setAdded({ alias: open.entry.alias, match });
              setOpen(null);
              setReload((value) => value + 1);
            }}
          />
        )}
      </section>
    </div>
  );
}
