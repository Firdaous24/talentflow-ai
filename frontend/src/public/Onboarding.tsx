import { useState } from "react";
import type { FormEvent } from "react";
import { Link, Navigate, useNavigate } from "react-router-dom";
import { Trans, useTranslation } from "react-i18next";
import { BriefcaseBusiness, Check, LogOut, UserRound } from "lucide-react";
import type { Locale } from "../auth/api";
import { useAuth } from "../auth/AuthContext";
import { Skeleton } from "../components/ui";
import { currentLanguage } from "../i18n";
import { pendingClaimPath } from "./claimIntent";
import { Notice, useDocumentTitle, useErrorText } from "./shared";

const ROLES = [
  { id: "candidate", icon: UserRound },
  { id: "recruiter", icon: BriefcaseBusiness },
] as const;

/**
 * The last step of sign-up (ADR 0001): Clerk verified the address; the account here gets its
 * role, the accepted terms (a versioned consent) and the optional consents. Nothing goes to Clerk.
 */
export function Onboarding() {
  const { t } = useTranslation();
  const errorText = useErrorText();
  const navigate = useNavigate();
  const { state, completeOnboarding, logout } = useAuth();
  const [role, setRole] = useState<"candidate" | "recruiter" | null>(null);
  const [locale, setLocale] = useState<Locale>(currentLanguage());
  const [accepted, setAccepted] = useState(false);
  const [marketing, setMarketing] = useState(false);
  const [touched, setTouched] = useState(false);
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<{ text: string; tone: "warning" | "error" } | null>(null);
  useDocumentTitle(t("onboarding.title"));

  if (state.status === "loading") return <div className="auth-page skeleton-stack" aria-busy="true"><Skeleton width="50%" height={30} /><Skeleton width="80%" /></div>;
  if (state.status === "anonymous") return <Navigate to="/register" replace />;
  if (state.status === "authenticated" && !busy) return <Navigate to={pendingClaimPath() ?? "/account"} replace />;
  if (state.status === "unavailable") return <div className="auth-page"><Notice tone={errorText(state.error).tone}>{errorText(state.error).text}</Notice></div>;

  const roleError = touched && !role ? t("common.errors.validation") : undefined;
  const termsError = touched && !accepted ? t("onboarding.termsRequired") : undefined;

  async function submit(event: FormEvent) {
    event.preventDefault();
    setTouched(true);
    setFailure(null);
    if (!role || !accepted || busy) return;
    setBusy(true);
    try {
      await completeOnboarding({ role, locale, accept_terms: true, marketing });
      navigate(pendingClaimPath() ?? "/account", { replace: true });
    } catch (error) {
      setFailure(errorText(error));
      setBusy(false);
    }
  }

  return (
    <div className="auth-page wide">
      <div className="auth-heading">
        <span className="eyebrow">{t("onboarding.eyebrow")}</span>
        <h1>{t("onboarding.heading")}</h1>
        <p>{t("onboarding.lead")}</p>
      </div>
      <form className="auth-form onboarding-form" onSubmit={(event) => void submit(event)} noValidate>
        <fieldset className="role-choice" aria-invalid={roleError ? true : undefined} aria-describedby={roleError ? "role-error" : undefined}>
          <legend className="visually-hidden">{t("onboarding.roleLegend")}</legend>
          <ul className="role-grid">
            {ROLES.map(({ id, icon: Icon }) => {
              const points = t(`roles.${id}.points`, { returnObjects: true }) as string[];
              return (
                <li key={id}>
                  <label className={`role-card card${role === id ? " is-selected" : ""}`}>
                    <input type="radio" name="role" value={id} checked={role === id} onChange={() => setRole(id)} />
                    <span className="role-icon"><Icon size={24} aria-hidden="true" /></span>
                    <span className="role-name">{t(`roles.${id}.name`)}</span>
                    <ul className="role-points">
                      {points.map((point) => <li key={point}><Check size={15} aria-hidden="true" />{point}</li>)}
                    </ul>
                  </label>
                </li>
              );
            })}
          </ul>
          {roleError && <p id="role-error" className="auth-error">{roleError}</p>}
        </fieldset>
        <div className="auth-panel card">
          <div className="auth-field">
            <label htmlFor="onboarding-locale">{t("onboarding.locale")}</label>
            <select id="onboarding-locale" value={locale} onChange={(event) => setLocale(event.target.value as Locale)}>
              <option value="fr">{t("common.language.fr")}</option>
              <option value="en">{t("common.language.en")}</option>
              <option value="ar">{t("common.language.ar")}</option>
            </select>
          </div>
          <fieldset className="consent-group">
            <label className="check">
              <input type="checkbox" checked={accepted} onChange={(event) => setAccepted(event.target.checked)} aria-invalid={termsError ? true : undefined} aria-describedby={termsError ? "terms-error" : undefined} />
              <span><Trans i18nKey="onboarding.terms" components={{ terms: <Link to="/legal/terms" target="_blank" rel="noopener" />, privacy: <Link to="/legal/privacy" target="_blank" rel="noopener" /> }} /></span>
            </label>
            {termsError && <p id="terms-error" className="auth-error">{termsError}</p>}
            <label className="check">
              <input type="checkbox" checked={marketing} onChange={(event) => setMarketing(event.target.checked)} />
              <span>{t("onboarding.marketing")}</span>
            </label>
          </fieldset>
          {failure && <Notice tone={failure.tone}>{failure.text}</Notice>}
          <button type="submit" className={`button primary auth-submit${busy ? " is-busy" : ""}`} disabled={busy}>
            {busy && <span className="busy-dot" aria-hidden="true" />}
            {busy ? t("onboarding.submitting") : t("onboarding.submit")}
          </button>
        </div>
      </form>
      <p className="auth-switch">
        {t("onboarding.notYou")}{" "}
        <button type="button" className="text-button" onClick={() => void logout()}><LogOut size={14} aria-hidden="true" />{t("account.logout")}</button>
      </p>
    </div>
  );
}
