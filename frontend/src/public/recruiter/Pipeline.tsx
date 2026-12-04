import { Fragment, useCallback, useEffect, useId, useRef, useState } from "react";
import type { DragEvent, FormEvent, KeyboardEvent } from "react";
import { Link, NavLink, useParams } from "react-router-dom";
import { useTranslation } from "react-i18next";
import type { TFunction } from "i18next";
import { ArrowDown, ArrowLeft, ArrowUp, ChevronDown, GripVertical, History, Info, Plus, Settings2, Trash2 } from "lucide-react";
import { Badge, Skeleton } from "../../components/ui";
import { Notice, useDocumentTitle } from "../shared";
import { formatDate } from "../candidate/shared";
import type { Failure } from "../candidate/shared";
import { recruiterApi } from "./api";
import type { MatchHistory, OrgJobDetail, Pipeline, PipelineCard, Stage, StageLabel } from "./api";
import { useRecruiterError } from "./errors";
import { intlLocale } from "../../i18n";
import "./recruiter.css";

/**
 * Kanban of an offer. A move is always one person's explicit action: drag and drop,
 * or the keyboard menu « Déplacer vers… » on every card. The API records who moved
 * whom and when; no column, « Décision » included, sends anything to the candidate.
 * Cards are anonymous and ordered by time in the stage, never by the ranking.
 */

export function stageName(t: TFunction, stage: StageLabel): string {
  return stage.name ?? (stage.key ? t(`recruiter.pipeline.stages.${stage.key}`) : "—");
}

export function JobTabs({ jobId }: { jobId: string }) {
  const { t } = useTranslation();
  return (
    <nav className="job-tabs" aria-label={t("recruiter.tabs.label")}>
      <NavLink to={`/account/jobs/${jobId}`} end>{t("recruiter.tabs.ranking")}</NavLink>
      <NavLink to={`/account/jobs/${jobId}/pipeline`}>{t("recruiter.tabs.pipeline")}</NavLink>
      <NavLink to={`/account/jobs/${jobId}/compare`}>{t("recruiter.tabs.compare")}</NavLink>
      <NavLink to={`/account/jobs/${jobId}/discover`}>{t("recruiter.tabs.discover")}</NavLink>
    </nav>
  );
}

/** Each count stays on one line with its label (a narrow card wraps between counts, never inside one). */
function Counts({ t, card }: { t: TFunction; card: PipelineCard }) {
  if (!card.counts) return <>{t("recruiter.pipeline.computing")}</>;
  const c = card.counts;
  const parts = [
    `${c.required_documented}/${c.required_total} ${t("recruiter.ranking.required")}`,
    `${c.preferred_documented}/${c.preferred_total} ${t("recruiter.ranking.preferred")}`,
    `${c.needs_review} ${t("recruiter.ranking.needsReview")}`,
  ];
  return <>{parts.map((part, index) => <Fragment key={part}>{index > 0 && " · "}<span>{part}</span></Fragment>)}</>;
}

function MoveMenu({ card, current, stages, onMove, buttonRef }: { card: PipelineCard; current: Stage; stages: Stage[]; onMove: (target: Stage) => void; buttonRef: (node: HTMLButtonElement | null) => void }) {
  const { t } = useTranslation();
  const menuId = useId();
  const [open, setOpen] = useState(false);
  const items = useRef<(HTMLButtonElement | null)[]>([]);
  const button = useRef<HTMLButtonElement | null>(null);
  const targets = stages.filter((stage) => stage.id !== current.id);
  const alias = t("recruiter.ranking.alias", { alias: card.alias });

  useEffect(() => {
    if (open) items.current[0]?.focus();
  }, [open]);

  function close(returnFocus = true) {
    setOpen(false);
    if (returnFocus) button.current?.focus();
  }

  function onKeyDown(event: KeyboardEvent<HTMLUListElement>) {
    const index = items.current.findIndex((item) => item === document.activeElement);
    const last = targets.length - 1;
    const focus = (next: number) => items.current[next]?.focus();
    if (event.key === "ArrowDown") focus(index >= last ? 0 : index + 1);
    else if (event.key === "ArrowUp") focus(index <= 0 ? last : index - 1);
    else if (event.key === "Home") focus(0);
    else if (event.key === "End") focus(last);
    else if (event.key === "Escape") close();
    else if (event.key === "Tab") close(false);
    else return;
    event.preventDefault();
  }

  return (
    <div
      className="move-menu"
      onBlur={(event) => {
        // Focus left the button and its menu (click elsewhere, Tab): close without moving anyone.
        if (open && !event.currentTarget.contains(event.relatedTarget as Node | null)) setOpen(false);
      }}
    >
      <button
        ref={(node) => { button.current = node; buttonRef(node); }}
        type="button"
        className="button ghost small"
        aria-haspopup="menu"
        aria-expanded={open}
        aria-controls={open ? menuId : undefined}
        aria-label={t("recruiter.pipeline.moveLabel", { alias })}
        onClick={() => setOpen((value) => !value)}
        onKeyDown={(event) => {
          if (event.key === "ArrowDown" && !open) {
            event.preventDefault();
            setOpen(true);
          }
        }}
      >
        {t("recruiter.pipeline.move")}<ChevronDown size={14} aria-hidden="true" />
      </button>
      {open && (
        <ul id={menuId} role="menu" aria-label={t("recruiter.pipeline.moveMenu", { alias })} className="move-menu-list" onKeyDown={onKeyDown}>
          {targets.map((stage, index) => (
            <li key={stage.id} role="none">
              <button
                ref={(node) => { items.current[index] = node; }}
                type="button"
                role="menuitem"
                tabIndex={-1}
                onClick={() => { setOpen(false); onMove(stage); }}
              >
                {stageName(t, stage)}
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function HistoryList({ org, matchId, version }: { org: string; matchId: string; version: number }) {
  const { t, i18n } = useTranslation();
  const toFailure = useRecruiterError();
  const [history, setHistory] = useState<MatchHistory | null>(null);
  const [failure, setFailure] = useState<Failure>(null);
  useEffect(() => {
    let active = true;
    recruiterApi(org).history(matchId).then((value) => active && setHistory(value)).catch((error) => active && setFailure(toFailure(error)));
    return () => {
      active = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [org, matchId, version]);
  if (failure) return <Notice tone={failure.tone}>{failure.text}</Notice>;
  if (!history) return <Skeleton width="80%" />;
  const time = (value: string) => new Date(value).toLocaleString(intlLocale(i18n.language), { dateStyle: "medium", timeStyle: "short" });
  return (
    <ol className="pipeline-history" aria-label={t("recruiter.pipeline.historyTitle")}>
      {history.events.map((event) => (
        <li key={event.id}>
          <time dateTime={event.at}>{time(event.at)}</time>{" · "}
          {t("recruiter.pipeline.historyMove", { actor: event.actor_email ?? t("recruiter.pipeline.deletedAccount"), from: stageName(t, event.from_stage), to: stageName(t, event.to_stage) })}
        </li>
      ))}
      <li><time dateTime={history.entered_at}>{formatDate(history.entered_at, i18n.language)}</time>{" · "}{t("recruiter.pipeline.historyEntered")}</li>
    </ol>
  );
}

function Card({ org, jobId, card, stage, stages, onMove, onDragStart, onDragEnd, buttonRef, historyVersion }: {
  org: string; jobId: string; card: PipelineCard; stage: Stage; stages: Stage[]; onMove: (card: PipelineCard, from: Stage, to: Stage) => void;
  onDragStart: (card: PipelineCard, from: Stage) => void; onDragEnd: () => void; buttonRef: (node: HTMLButtonElement | null) => void; historyVersion: number;
}) {
  const { t } = useTranslation();
  const [showHistory, setShowHistory] = useState(false);
  const historyId = useId();
  const alias = t("recruiter.ranking.alias", { alias: card.alias });
  return (
    <li
      className="kanban-card"
      draggable
      aria-label={alias}
      onDragStart={(event: DragEvent<HTMLLIElement>) => {
        event.dataTransfer.effectAllowed = "move";
        event.dataTransfer.setData("text/plain", card.match_id);
        onDragStart(card, stage);
      }}
      onDragEnd={onDragEnd}
    >
      <div className="kanban-card-head">
        <GripVertical size={15} aria-hidden="true" className="kanban-grip" />
        <strong className="ranking-alias">{alias}</strong>
      </div>
      <p className="kanban-counts"><Counts t={t} card={card} /></p>
      <div className="ranking-badges kanban-badges">
        <Badge tone="neutral">{t(`recruiter.ranking.source.${card.source}`)}</Badge>
        {card.identity_revealed && <Badge tone="violet">{t("recruiter.ranking.revealed")}</Badge>}
      </div>
      <div className="kanban-actions">
        <MoveMenu card={card} current={stage} stages={stages} onMove={(target) => onMove(card, stage, target)} buttonRef={buttonRef} />
        <button type="button" className="button ghost small" aria-expanded={showHistory} aria-controls={historyId} aria-label={t("recruiter.pipeline.historyLabel", { alias })} onClick={() => setShowHistory((value) => !value)}>
          <History size={14} aria-hidden="true" />{t("recruiter.pipeline.history")}
        </button>
        {card.status === "current" && <Link className="link-button" to={`/account/jobs/${jobId}?match=${card.match_id}`}>{t("recruiter.pipeline.evidence")}</Link>}
      </div>
      {showHistory && <div id={historyId}><HistoryList org={org} matchId={card.match_id} version={historyVersion} /></div>}
    </li>
  );
}

function StageSettings({ org, stages, onChange }: { org: string; stages: Stage[]; onChange: () => void }) {
  const { t } = useTranslation();
  const toFailure = useRecruiterError();
  const newId = useId();
  const [name, setName] = useState("");
  const [renaming, setRenaming] = useState<Record<string, string>>({});
  const [failure, setFailure] = useState<Failure>(null);
  const api = recruiterApi(org);

  async function run(action: () => Promise<unknown>) {
    setFailure(null);
    try {
      await action();
      onChange();
    } catch (error) {
      setFailure(toFailure(error));
    }
  }

  async function add(event: FormEvent) {
    event.preventDefault();
    if (!name.trim()) return;
    await run(() => api.createStage(name.trim()));
    setName("");
  }

  return (
    <details className="card account-card stage-settings">
      <summary><Settings2 size={16} aria-hidden="true" />{t("recruiter.pipeline.settings")}</summary>
      <p className="subtle">{t("recruiter.pipeline.settingsLead")}</p>
      <ol className="stage-list" aria-label={t("recruiter.pipeline.settings")}>
        {stages.map((stage, index) => {
          const label = stageName(t, stage);
          const draft = renaming[stage.id] ?? "";
          return (
            <li key={stage.id} className="stage-row">
              <form className="stage-rename" onSubmit={(event) => { event.preventDefault(); if (draft.trim()) void run(() => api.updateStage(stage.id, { name: draft.trim() })).then(() => setRenaming((value) => ({ ...value, [stage.id]: "" }))); }}>
                <label htmlFor={`stage-${stage.id}`}>{t("recruiter.pipeline.renameLabel", { stage: label })}</label>
                <input id={`stage-${stage.id}`} dir="auto" maxLength={60} placeholder={label} value={draft} onChange={(event) => setRenaming((value) => ({ ...value, [stage.id]: event.target.value }))} />
                <button type="submit" className="button ghost small" disabled={!draft.trim()}>{t("recruiter.pipeline.rename")}</button>
              </form>
              <span className="subtle">{t("recruiter.pipeline.stageCount", { count: stage.match_count })}</span>
              <span className="stage-row-actions">
                <button type="button" className="icon-button" disabled={index === 0} aria-label={t("recruiter.pipeline.moveUp", { stage: label })} onClick={() => void run(() => api.updateStage(stage.id, { position: index }))}><ArrowUp size={15} aria-hidden="true" /></button>
                <button type="button" className="icon-button" disabled={index === stages.length - 1} aria-label={t("recruiter.pipeline.moveDown", { stage: label })} onClick={() => void run(() => api.updateStage(stage.id, { position: index + 2 }))}><ArrowDown size={15} aria-hidden="true" /></button>
                <button type="button" className="icon-button" disabled={stage.match_count > 0 || stages.length <= 1} aria-label={t("recruiter.pipeline.deleteStage", { stage: label })} onClick={() => void run(() => api.deleteStage(stage.id))}><Trash2 size={15} aria-hidden="true" /></button>
              </span>
            </li>
          );
        })}
      </ol>
      <p className="subtle">{t("recruiter.pipeline.deleteHint")}</p>
      <form className="stage-add" onSubmit={(event) => void add(event)}>
        <label htmlFor={newId}>{t("recruiter.pipeline.newStage")}</label>
        <input id={newId} dir="auto" maxLength={60} value={name} onChange={(event) => setName(event.target.value)} />
        <button type="submit" className="button secondary small" disabled={!name.trim() || stages.length >= 12}><Plus size={14} aria-hidden="true" />{t("recruiter.pipeline.addStage")}</button>
      </form>
      {failure && <Notice tone={failure.tone}>{failure.text}</Notice>}
    </details>
  );
}

export function PipelinePage({ org }: { org: string | null }) {
  const { t } = useTranslation();
  const toFailure = useRecruiterError();
  const { id = "" } = useParams();
  const [job, setJob] = useState<OrgJobDetail | null>(null);
  const [board, setBoard] = useState<Pipeline | null>(null);
  const [orgStages, setOrgStages] = useState<Stage[]>([]);
  const [failure, setFailure] = useState<Failure>(null);
  const [announcement, setAnnouncement] = useState("");
  // A ref, not state: the browser fires dragover before React re-renders after dragstart.
  const dragging = useRef<{ card: PipelineCard; from: Stage } | null>(null);
  const [over, setOver] = useState<string | null>(null);
  const [historyVersion, setHistoryVersion] = useState(0);
  const menuButtons = useRef(new Map<string, HTMLButtonElement>());
  const focusAfterMove = useRef<string | null>(null);
  useDocumentTitle(t("recruiter.pipeline.title"));

  const load = useCallback(async () => {
    if (!org) return;
    try {
      const [pipeline, stages] = await Promise.all([recruiterApi(org).pipeline(id), recruiterApi(org).stages()]);
      setBoard(pipeline);
      setOrgStages(stages);
    } catch (error) {
      setFailure(toFailure(error));
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [org, id]);

  useEffect(() => {
    if (!org) return;
    let active = true;
    recruiterApi(org).job(id).then((value) => active && setJob(value)).catch((error) => active && setFailure(toFailure(error)));
    void load();
    return () => {
      active = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [org, id, load]);

  useEffect(() => {
    // After a move, keyboard focus follows the card to its new column.
    const target = focusAfterMove.current;
    if (target) {
      focusAfterMove.current = null;
      menuButtons.current.get(target)?.focus();
    }
  }, [board]);

  if (!org) return <Notice tone="info">{t("recruiter.noOrg")}</Notice>;
  const api = recruiterApi(org);

  async function move(card: PipelineCard, from: Stage, to: Stage) {
    if (from.id === to.id) return;
    setFailure(null);
    try {
      const result = await api.move(card.match_id, from.id, to.id);
      focusAfterMove.current = card.match_id;
      setBoard((current) => current && {
        ...current,
        columns: current.columns.map((column) => {
          const cards = column.cards.filter((item) => item.match_id !== card.match_id);
          if (column.stage.id === to.id) cards.push(result.card);
          return { stage: { ...column.stage, match_count: cards.length }, cards };
        }),
      });
      setHistoryVersion((value) => value + 1);
      setOrgStages((current) => current.map((stage) => ({ ...stage, match_count: stage.match_count + (stage.id === to.id ? 1 : stage.id === from.id ? -1 : 0) })));
      setAnnouncement(t("recruiter.pipeline.moved", { alias: t("recruiter.ranking.alias", { alias: card.alias }), from: stageName(t, from), to: stageName(t, to) }));
    } catch (error) {
      setFailure(toFailure(error));
      void load();
    }
  }

  function dropOn(stage: Stage) {
    return {
      onDragOver: (event: DragEvent<HTMLElement>) => {
        if (!dragging.current || dragging.current.from.id === stage.id) return;
        event.preventDefault();
        event.dataTransfer.dropEffect = "move";
        setOver(stage.id);
      },
      onDragLeave: () => setOver((value) => (value === stage.id ? null : value)),
      onDrop: (event: DragEvent<HTMLElement>) => {
        event.preventDefault();
        setOver(null);
        const dragged = dragging.current;
        dragging.current = null;
        if (dragged && dragged.from.id !== stage.id) void move(dragged.card, dragged.from, stage);
      },
    };
  }

  const stages = board?.columns.map((column) => column.stage) ?? [];
  return (
    <div className="candidate-page">
      <Link to="/account/jobs" className="back-link"><ArrowLeft size={15} aria-hidden="true" />{t("recruiter.jobs.back")}</Link>
      <div className="page-heading">
        <div>
          <h2 className="candidate-title"><bdi>{job?.title || t("recruiter.jobs.untitled")}</bdi></h2>
          <p>{t("recruiter.pipeline.lead")}</p>
        </div>
      </div>
      <JobTabs jobId={id} />
      {failure && <Notice tone={failure.tone}>{failure.text}</Notice>}
      <div className="ranking-notice" role="note">
        <Info size={16} aria-hidden="true" />
        <div>
          <strong>{t("recruiter.pipeline.notice")}</strong>
          <span>{t("recruiter.pipeline.keyboard")}</span>
        </div>
      </div>
      <p className="visually-hidden" role="status" aria-live="polite">{announcement}</p>
      {!board ? (
        !failure && <div className="card account-card skeleton-stack" aria-busy="true"><Skeleton width="60%" /><Skeleton width="90%" /></div>
      ) : (
        <>
          <section className="kanban" aria-labelledby="kanban-heading">
            <h3 id="kanban-heading" className="visually-hidden">{t("recruiter.pipeline.title")}</h3>
            {board.columns.map(({ stage, cards }) => {
              const label = stageName(t, stage);
              return (
                <section key={stage.id} className={`kanban-column${over === stage.id ? " is-drop-target" : ""}`} aria-labelledby={`column-${stage.id}`} {...dropOn(stage)}>
                  <header className="kanban-column-head">
                    <h4 id={`column-${stage.id}`}>{label}</h4>
                    <span className="kanban-count">{t("recruiter.pipeline.columnCount", { count: cards.length })}</span>
                  </header>
                  {stage.key === "decision" && <p className="kanban-decision-note">{t("recruiter.pipeline.decisionNote")}</p>}
                  {cards.length === 0 ? (
                    <p className="kanban-empty">{t("recruiter.pipeline.emptyColumn")}</p>
                  ) : (
                    <ul className="kanban-cards" aria-label={t("recruiter.pipeline.columnCards", { stage: label })}>
                      {cards.map((card) => (
                        <Card
                          key={card.match_id}
                          org={org}
                          jobId={id}
                          card={card}
                          stage={stage}
                          stages={stages}
                          onMove={(item, from, to) => void move(item, from, to)}
                          onDragStart={(item, from) => { dragging.current = { card: item, from }; }}
                          onDragEnd={() => { dragging.current = null; setOver(null); }}
                          buttonRef={(node) => { if (node) menuButtons.current.set(card.match_id, node); else menuButtons.current.delete(card.match_id); }}
                          historyVersion={historyVersion}
                        />
                      ))}
                    </ul>
                  )}
                </section>
              );
            })}
          </section>
          <p className="subtle">{t("recruiter.pipeline.order")}</p>
          <StageSettings org={org} stages={orgStages} onChange={() => void load()} />
        </>
      )}
    </div>
  );
}
