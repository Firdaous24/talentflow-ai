import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { useTranslation } from "react-i18next";
import type { TFunction } from "i18next";
import { Bell, BellOff, Briefcase, Trash2, UserRoundPlus } from "lucide-react";
import type { LucideIcon } from "lucide-react";
import { authApi } from "../auth/api";
import type { Consents, NotificationCounts, NotificationItem, NotificationKind, Notifications, Role } from "../auth/api";
import { Skeleton } from "../components/ui";
import { intlLocale } from "../i18n";
import { notificationsChanged } from "./NotificationBell";
import { Notice, useDocumentTitle, useErrorText } from "./shared";

/**
 * In-app notifications. Nothing is created without the `notifications` consent,
 * which this page grants or withdraws (effect immediate); nothing is ever e-mailed.
 * Counts are shown as counts, never as a percentage.
 */
type Failure = { text: string; tone: "warning" | "error" } | null;
const ICONS: Record<NotificationKind, LucideIcon> = { offer_published: Briefcase, profile_added: UserRoundPlus, application_received: UserRoundPlus };

function dateTime(value: string, language: string) {
  return new Intl.DateTimeFormat(intlLocale(language), { dateStyle: "medium", timeStyle: "short" }).format(new Date(value));
}

export function countsText(t: TFunction, counts: NotificationCounts): string {
  return [
    `${counts.required_documented}/${counts.required_total} ${t("candidate.coverage.required")}`,
    `${counts.preferred_documented}/${counts.preferred_total} ${t("candidate.coverage.preferred")}`,
    `${counts.needs_review} ${t("candidate.coverage.needsReview")}`,
  ].join(" · ");
}

function message(t: TFunction, item: NotificationItem): string {
  return t(`notifications.kinds.${item.kind}`, { title: item.job_title || t("notifications.untitled"), organization: item.organization ?? "", alias: item.alias ?? "" });
}

function target(t: TFunction, item: NotificationItem): { to: string; label: string } | null {
  if (item.kind === "application_received") return item.job_id && item.match_id ? { to: `/account/jobs/${item.job_id}?match=${item.match_id}`, label: t("notifications.openEvidence") } : null;
  return item.job_id && item.still_public ? { to: `/account/recommendations/${item.job_id}`, label: t("notifications.openOffer") } : null;
}

function Row({ item, busy, onRead, onDelete }: { item: NotificationItem; busy: boolean; onRead: () => void; onDelete: () => void }) {
  const { t, i18n } = useTranslation();
  const Icon = ICONS[item.kind];
  const unread = item.read_at === null;
  const text = message(t, item);
  const link = target(t, item);
  return (
    <li className={`notification-item${unread ? " unread" : ""}`} aria-label={text}>
      <span className="notification-icon" aria-hidden="true"><Icon size={16} /></span>
      <div className="notification-body">
        <p className="notification-text">
          {unread && <span className="notification-unread">{t("notifications.unread")}</span>}
          {text}
        </p>
        {item.counts && <p className="notification-counts">{t("notifications.counts", { counts: countsText(t, item.counts) })}</p>}
        {item.kind !== "application_received" && !item.still_public && <p className="subtle">{t("notifications.notPublic")}</p>}
        <p className="subtle">{t("notifications.received", { date: dateTime(item.created_at, i18n.language) })}</p>
        <div className="notification-actions">
          {link && <Link to={link.to} onClick={() => unread && void authApi.readNotification(item.id).then(notificationsChanged).catch(() => undefined)}>{link.label}</Link>}
          {unread && <button type="button" className="button ghost small" disabled={busy} aria-label={`${t("notifications.markRead")} · ${text}`} onClick={onRead}>{t("notifications.markRead")}</button>}
          <button type="button" className="button ghost small" disabled={busy} aria-label={`${t("notifications.delete")} · ${text}`} onClick={onDelete}>
            <Trash2 size={14} aria-hidden="true" />
            {t("notifications.delete")}
          </button>
        </div>
      </div>
    </li>
  );
}

export function NotificationsPage({ role, onConsents }: { role: Role; onConsents?: (value: Consents) => void }) {
  const { t, i18n } = useTranslation();
  const errorText = useErrorText();
  useDocumentTitle(t("notifications.title"));
  const [data, setData] = useState<Notifications | null>(null);
  const [since, setSince] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<Failure>(null);

  const load = useCallback(async () => {
    const [list, consents] = await Promise.all([authApi.notifications(), authApi.consents()]);
    setData(list);
    setSince(consents.consents.find((item) => item.purpose === "notifications" && item.granted)?.granted_at ?? null);
  }, []);

  useEffect(() => {
    load().catch((error) => setFailure(errorText(error)));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [load]);

  async function run(action: () => Promise<unknown>) {
    setBusy(true);
    setFailure(null);
    try {
      await action();
      await load();
      notificationsChanged();
    } catch (error) {
      setFailure(errorText(error));
    } finally {
      setBusy(false);
    }
  }

  const enabled = !!data?.enabled;
  return (
    <div className="candidate-page notifications-page">
      <div className="page-heading">
        <div>
          <h2 className="candidate-title">{t("notifications.title")}</h2>
          <p>{t("notifications.lead")}</p>
        </div>
      </div>
      {failure && <Notice tone={failure.tone}>{failure.text}</Notice>}
      <section className="card account-card" aria-labelledby="notifications-consent-heading">
        <h2 id="notifications-consent-heading">{enabled ? <Bell size={19} aria-hidden="true" /> : <BellOff size={19} aria-hidden="true" />}{t("notifications.optInTitle")}</h2>
        <p>{t(`notifications.what.${role}`)}</p>
        <label className="switch">
          <input type="checkbox" role="switch" checked={enabled} disabled={!data || busy} onChange={(event) => void run(async () => onConsents?.(await authApi.setConsent("notifications", event.target.checked)))} />
          <span>{t("notifications.switch")}</span>
        </label>
        <p className="subtle" role="status">{enabled && since ? t("notifications.on", { date: dateTime(since, i18n.language) }) : t("notifications.off")}</p>
      </section>
      <section className="card account-card" aria-labelledby="notifications-list-heading">
        <h2 id="notifications-list-heading">{t("notifications.listTitle")}</h2>
        {!data ? (
          <div className="skeleton-stack"><Skeleton width="80%" /><Skeleton width="60%" /></div>
        ) : data.items.length === 0 ? (
          <p>{t("notifications.empty")}</p>
        ) : (
          <>
            <div className="criteria-actions">
              <button type="button" className="button secondary small" disabled={busy || data.unread === 0} onClick={() => void run(authApi.readAllNotifications)}>{t("notifications.markAllRead")}</button>
              <button type="button" className="button ghost small" disabled={busy} onClick={() => void run(authApi.deleteAllNotifications)}>{t("notifications.deleteAll")}</button>
            </div>
            <ul className="notification-list" aria-label={t("notifications.list")}>
              {data.items.map((item) => (
                <Row key={item.id} item={item} busy={busy} onRead={() => void run(() => authApi.readNotification(item.id))} onDelete={() => void run(() => authApi.deleteNotification(item.id))} />
              ))}
            </ul>
          </>
        )}
        <p className="subtle">{t("notifications.retention")}</p>
      </section>
    </div>
  );
}
