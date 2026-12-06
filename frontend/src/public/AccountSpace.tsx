import { lazy, Suspense, useEffect, useState } from "react";
import type { FormEvent } from "react";
import { Link, Navigate, NavLink, Route, Routes } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { Building2, KeyRound, LogOut, ShieldCheck, Trash2, UsersRound } from "lucide-react";
import { authApi } from "../auth/api";
import type { Account, CandidateOverview, Consents, Locale, Organization } from "../auth/api";
import { peekExitNotice, ReverificationCancelled, useAuth } from "../auth/AuthContext";
import { Skeleton } from "../components/ui";
import { intlLocale, setLanguage } from "../i18n";
import { CandidateHome, CandidateNav, DataPanel } from "./candidate/Home";
import { pendingClaimPath } from "./claimIntent";
import { NotificationBell } from "./NotificationBell";
import { Field, Notice, useDocumentTitle, useErrorText } from "./shared";
import "./candidate/candidate.css";

type Failure = { text: string; tone: "warning" | "error" } | null;

// The CV and job-post pages load on demand: the public pages and the demo stay light.
const CvPage = lazy(() => import("./candidate/CvPage").then((module) => ({ default: module.CvPage })));
const OffersPage = lazy(() => import("./candidate/Offers").then((module) => ({ default: module.OffersPage })));
const OfferPage = lazy(() => import("./candidate/Offers").then((module) => ({ default: module.OfferPage })));
const JobsPage = lazy(() => import("./recruiter/Jobs").then((module) => ({ default: module.JobsPage })));
const JobPage = lazy(() => import("./recruiter/Jobs").then((module) => ({ default: module.JobPage })));
const PipelinePage = lazy(() => import("./recruiter/Pipeline").then((module) => ({ default: module.PipelinePage })));
const ComparePage = lazy(() => import("./recruiter/Compare").then((module) => ({ default: module.ComparePage })));
// Phase 10: recommendations, discovery and in-app notifications.
const RecommendationsPage = lazy(() => import("./candidate/Recommendations").then((module) => ({ default: module.RecommendationsPage })));
const RecommendationPage = lazy(() => import("./candidate/Recommendations").then((module) => ({ default: module.RecommendationPage })));
const DiscoverPage = lazy(() => import("./recruiter/Discover").then((module) => ({ default: module.DiscoverPage })));
const NotificationsPage = lazy(() => import("./Notifications").then((module) => ({ default: module.NotificationsPage })));
// Clerk's own components (security settings, second-factor prompt) load with Clerk, on demand.
const SecurityPanel = lazy(() => import("./ClerkPages").then((module) => ({ default: module.SecurityPanel })));
const SecondFactorPrompt = lazy(() => import("./ClerkPages").then((module) => ({ default: module.SecondFactorPrompt })));

function RecruiterNav() {
  const { t } = useTranslation();
  return (
    <nav className="candidate-nav" aria-label={t("recruiter.nav.label")}>
      <NavLink to="/account" end>{t("recruiter.nav.overview")}</NavLink>
      <NavLink to="/account/jobs">{t("recruiter.nav.jobs")}</NavLink>
    </nav>
  );
}

function formatDate(value: string, language: string) {
  return new Intl.DateTimeFormat(intlLocale(language), { dateStyle: "medium" }).format(new Date(value));
}

function CandidatePanel({ consents, onConsents }: { consents: Consents | null; onConsents: (value: Consents) => void }) {
  const { t } = useTranslation();
  const errorText = useErrorText();
  const [overview, setOverview] = useState<CandidateOverview | null>(null);
  const [failure, setFailure] = useState<Failure>(null);
  useEffect(() => {
    let active = true;
    authApi.candidateOverview().then((value) => active && setOverview(value)).catch((error) => active && setFailure(errorText(error)));
    return () => {
      active = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  const visible = consents?.consents.find((item) => item.purpose === "recruiter_visibility")?.granted ?? overview?.recruiter_visibility ?? false;

  async function toggle(next: boolean) {
    setFailure(null);
    try {
      onConsents(await authApi.setConsent("recruiter_visibility", next));
    } catch (error) {
      setFailure(errorText(error));
    }
  }

  return (
    <>
      <CandidateHome overview={overview} />
      <section className="card account-card" aria-labelledby="visibility-heading">
        <h2 id="visibility-heading"><UsersRound size={19} aria-hidden="true" />{t("account.candidate.visibilityTitle")}</h2>
        <p>{t("account.candidate.visibilityBody")}</p>
        <label className="switch">
          <input type="checkbox" role="switch" checked={visible} disabled={!consents} onChange={(event) => void toggle(event.target.checked)} />
          <span>{visible ? t("account.candidate.visibilityOn") : t("account.candidate.visibilityOff")}</span>
        </label>
        {failure && <Notice tone={failure.tone}>{failure.text}</Notice>}
      </section>
    </>
  );
}

function RecruiterPanel({ onCreated }: { onCreated: () => void }) {
  const { t } = useTranslation();
  const errorText = useErrorText();
  const [organizations, setOrganizations] = useState<Organization[] | null>(null);
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<Failure>(null);
  useEffect(() => {
    let active = true;
    authApi.organizations().then((value) => active && setOrganizations(value)).catch((error) => active && setFailure(errorText(error)));
    return () => {
      active = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function create(event: FormEvent) {
    event.preventDefault();
    if (busy || name.trim().length < 2) return;
    setBusy(true);
    setFailure(null);
    try {
      const created = await authApi.createOrganization(name.trim());
      setOrganizations((current) => [...(current ?? []), created]);
      setName("");
      onCreated();
    } catch (error) {
      setFailure(errorText(error));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="card account-card" aria-labelledby="org-heading">
      <h2 id="org-heading"><Building2 size={19} aria-hidden="true" />{t("account.recruiter.orgTitle")}</h2>
      {organizations === null ? (
        <Skeleton width="70%" />
      ) : organizations.length ? (
        <ul className="org-list" aria-label={t("account.recruiter.orgTitle")}>
          {organizations.map((organization) => (
            <li key={organization.id}>
              <strong>{organization.name}</strong>
              <span className="badge neutral">{t(`account.recruiter.${organization.org_role}`)}</span>
              <span className="subtle">{t("account.recruiter.members", { count: organization.member_count })}</span>
            </li>
          ))}
        </ul>
      ) : (
        <p>{t("account.recruiter.orgEmpty")}</p>
      )}
      {organizations !== null && organizations.length === 0 && (
        <form className="auth-form inline-form" onSubmit={(event) => void create(event)}>
          <Field label={t("account.recruiter.orgName")} value={name} minLength={2} maxLength={120} onChange={(event) => setName(event.target.value)} />
          <button type="submit" className="button primary" disabled={busy || name.trim().length < 2}>{t("account.recruiter.orgCreate")}</button>
        </form>
      )}
      <p className="subtle">{t("account.recruiter.next")}</p>
      {failure && <Notice tone={failure.tone}>{failure.text}</Notice>}
    </section>
  );
}

function ConsentsPanel({ consents, onConsents }: { consents: Consents | null; onConsents: (value: Consents) => void }) {
  const { t, i18n } = useTranslation();
  const errorText = useErrorText();
  const [failure, setFailure] = useState<Failure>(null);
  const byPurpose = Object.fromEntries((consents?.consents ?? []).map((item) => [item.purpose, item]));
  const describe = (purpose: "processing" | "marketing" | "notifications") => {
    const item = byPurpose[purpose];
    return item?.granted && item.granted_at ? t("account.granted", { date: formatDate(item.granted_at, i18n.language), version: item.policy_version }) : t("account.notGranted");
  };

  async function toggle(purpose: "marketing" | "notifications", next: boolean) {
    setFailure(null);
    try {
      onConsents(await authApi.setConsent(purpose, next));
    } catch (error) {
      setFailure(errorText(error));
    }
  }

  return (
    <section className="card account-card" aria-labelledby="consents-heading">
      <h2 id="consents-heading"><ShieldCheck size={19} aria-hidden="true" />{t("account.consentsTitle")}</h2>
      <p>{t("account.consentsLead")}</p>
      {consents ? (
        <ul className="consent-list">
          <li>
            <div><strong>{t("account.processing")}</strong><span className="subtle">{describe("processing")}</span><span className="subtle">{t("account.processingNote")}</span></div>
          </li>
          <li>
            <div><strong id="marketing-label">{t("account.marketing")}</strong><span className="subtle">{describe("marketing")}</span></div>
            <input type="checkbox" role="switch" aria-labelledby="marketing-label" checked={!!byPurpose.marketing?.granted} onChange={(event) => void toggle("marketing", event.target.checked)} />
          </li>
          <li>
            <div><strong id="notifications-label">{t("account.notifications")}</strong><span className="subtle">{describe("notifications")}</span><span className="subtle">{t("account.notificationsNote")}</span></div>
            <input type="checkbox" role="switch" aria-labelledby="notifications-label" checked={!!byPurpose.notifications?.granted} onChange={(event) => void toggle("notifications", event.target.checked)} />
          </li>
        </ul>
      ) : (
        <div className="skeleton-stack"><Skeleton width="90%" /><Skeleton width="60%" /></div>
      )}
      {failure && <Notice tone={failure.tone}>{failure.text}</Notice>}
    </section>
  );
}

function PreferencesPanel({ account, onAccount }: { account: Account; onAccount: (value: Account) => void }) {
  const { t } = useTranslation();
  const errorText = useErrorText();
  const [saved, setSaved] = useState(false);
  const [failure, setFailure] = useState<Failure>(null);

  async function change(locale: Locale) {
    setSaved(false);
    setFailure(null);
    try {
      onAccount(await authApi.updateLocale(locale));
      setLanguage(locale);
      setSaved(true);
    } catch (error) {
      setFailure(errorText(error));
    }
  }

  return (
    <section className="card account-card" aria-labelledby="preferences-heading">
      <h2 id="preferences-heading">{t("account.preferencesTitle")}</h2>
      <div className="auth-field">
        <label htmlFor="account-locale">{t("account.language")}</label>
        <select id="account-locale" value={account.locale} onChange={(event) => void change(event.target.value as Locale)}>
          <option value="fr">{t("common.language.fr")}</option>
          <option value="en">{t("common.language.en")}</option>
          <option value="ar">{t("common.language.ar")}</option>
        </select>
      </div>
      {saved && <Notice tone="success">{t("account.saved")}</Notice>}
      {failure && <Notice tone={failure.tone}>{failure.text}</Notice>}
    </section>
  );
}

function DeletePanel() {
  const { t } = useTranslation();
  const errorText = useErrorText();
  const { deleteAccount } = useAuth();
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<{ text: string; tone: "info" | "warning" | "error" } | null>(null);

  async function submit() {
    if (busy) return;
    setBusy(true);
    setFailure(null);
    try {
      // Clerk asks the person to confirm who they are when the last check is older than 10 minutes.
      await deleteAccount();
    } catch (error) {
      setBusy(false);
      setFailure(error instanceof ReverificationCancelled ? { text: t("account.deleteCancelled"), tone: "info" } : errorText(error));
    }
  }

  return (
    <section className="card account-card danger-zone" aria-labelledby="delete-heading">
      <h2 id="delete-heading"><Trash2 size={19} aria-hidden="true" />{t("account.deleteTitle")}</h2>
      <p>{t("account.deleteBody")}</p>
      <p className="subtle">{t("account.deleteHint")}</p>
      {failure && <Notice tone={failure.tone}>{failure.text}</Notice>}
      <button type="button" className="button secondary" disabled={busy} onClick={() => void submit()}>{t("account.deleteConfirm")}</button>
    </section>
  );
}

export function AccountSpace() {
  const { t } = useTranslation();
  const errorText = useErrorText();
  const { state, logout, setAccount, refresh } = useAuth();
  const [consents, setConsents] = useState<Consents | null>(null);
  const [failure, setFailure] = useState<Failure>(null);
  useDocumentTitle(t("account.title"));
  // Phase 11: a recruiter session reaches nothing before its second factor is confirmed.
  const authenticated = state.status === "authenticated" && !(state.account.mfa?.required && !state.account.mfa.verified);
  useEffect(() => {
    if (!authenticated) return;
    let active = true;
    authApi.consents().then((value) => active && setConsents(value)).catch((error) => active && setFailure(errorText(error)));
    return () => {
      active = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [authenticated]);

  if (state.status === "loading") return <div className="auth-page wide skeleton-stack" aria-busy="true"><Skeleton width="40%" height={34} /><Skeleton width="70%" /><Skeleton width="55%" /></div>;
  // After signing out or deleting the account, the home page says so; otherwise, sign in.
  if (state.status === "anonymous") return <Navigate to={peekExitNotice() ? "/welcome" : "/login"} replace />;
  if (state.status === "onboarding") return <Navigate to="/onboarding" replace />;
  if (state.status === "unavailable") return <div className="auth-page"><Notice tone={errorText(state.error).tone}>{errorText(state.error).text}</Notice></div>;
  const { account } = state;
  // A claim link opened before signing in (kept in memory only) comes back first.
  const claim = pendingClaimPath();
  if (claim) return <Navigate to={claim} replace />;

  async function signOut() {
    await logout().catch(() => undefined);
  }

  if (account.mfa?.required && !account.mfa.verified) {
    return (
      <div className="account-page">
        <div className="page-heading account-heading">
          <div>
            <span className="eyebrow">{t(`account.eyebrow.${account.role}`)}</span>
            <h1>{t("mfa.title")}</h1>
            <p>{t("account.signedInAs", { email: account.email })}</p>
          </div>
          <div className="account-actions">
            <button type="button" className="button secondary" onClick={() => void signOut()}><LogOut size={16} aria-hidden="true" />{t("account.logout")}</button>
          </div>
        </div>
        <Suspense fallback={<div className="card account-card skeleton-stack" aria-busy="true"><Skeleton width="40%" height={24} /><Skeleton width="75%" /></div>}>
          <SecondFactorPrompt />
        </Suspense>
      </div>
    );
  }

  return (
    <div className="account-page">
      <div className="page-heading account-heading">
        <div>
          <span className="eyebrow">{t(`account.eyebrow.${account.role}`)}</span>
          <h1>{t("account.heading")}</h1>
          <p>{t("account.signedInAs", { email: account.email })}</p>
        </div>
        <div className="account-actions">
          <NotificationBell />
          <Link to="/account/security" className="button ghost"><KeyRound size={16} aria-hidden="true" />{t("account.securityLink")}</Link>
          <button type="button" className="button secondary" onClick={() => void signOut()}><LogOut size={16} aria-hidden="true" />{t("account.logout")}</button>
        </div>
      </div>
      {failure && <Notice tone={failure.tone}>{failure.text}</Notice>}
      {account.role === "candidate" && <CandidateNav />}
      {account.role === "recruiter" && <RecruiterNav />}
      <Suspense fallback={<div className="card account-card skeleton-stack" aria-busy="true"><Skeleton width="40%" height={24} /><Skeleton width="75%" /></div>}>
      <Routes>
        <Route
          index
          element={
            <div className="account-grid">
              {account.role === "candidate" && <CandidatePanel consents={consents} onConsents={setConsents} />}
              {account.role === "recruiter" && <RecruiterPanel onCreated={() => void refresh()} />}
              <ConsentsPanel consents={consents} onConsents={setConsents} />
              <PreferencesPanel account={account} onAccount={setAccount} />
              <DataPanel />
              <DeletePanel />
            </div>
          }
        />
        {account.role === "candidate" && (
          <>
            <Route path="cv" element={<CvPage />} />
            <Route path="offers" element={<OffersPage />} />
            <Route path="offers/:id" element={<OfferPage />} />
            <Route path="recommendations" element={<RecommendationsPage />} />
            <Route path="recommendations/:id" element={<RecommendationPage />} />
          </>
        )}
        {account.role === "recruiter" && (
          <>
            <Route path="jobs" element={<JobsPage org={account.organizations[0]?.id ?? null} />} />
            <Route path="jobs/:id" element={<JobPage org={account.organizations[0]?.id ?? null} />} />
            <Route path="jobs/:id/pipeline" element={<PipelinePage org={account.organizations[0]?.id ?? null} />} />
            <Route path="jobs/:id/compare" element={<ComparePage org={account.organizations[0]?.id ?? null} />} />
            <Route path="jobs/:id/discover" element={<DiscoverPage org={account.organizations[0]?.id ?? null} />} />
          </>
        )}
        <Route path="notifications" element={<NotificationsPage role={account.role} onConsents={setConsents} />} />
        <Route path="security/*" element={<SecurityPanel />} />
        <Route path="*" element={<Navigate to="/account" replace />} />
      </Routes>
      </Suspense>
    </div>
  );
}
