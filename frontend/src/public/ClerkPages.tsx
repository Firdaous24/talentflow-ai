import { useLayoutEffect, useState } from "react";
import { Navigate } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { KeyRound, ShieldCheck } from "lucide-react";
import { SignIn, SignUp, UserProfile, useUser } from "@clerk/react";
import { ReverificationCancelled, useAuth } from "../auth/AuthContext";
import { Notice, useDocumentTitle, useErrorText } from "./shared";

/** Clerk's sign-in, sign-up and security forms inside our own page layout (loaded on demand). */
/** Once Clerk has a session, our account state decides where to go (onboarding or the space). */
function SignedInRedirect() {
  const { state } = useAuth();
  if (state.status === "onboarding") return <Navigate to="/onboarding" replace />;
  if (state.status === "authenticated") return <Navigate to="/account" replace />;
  return null;
}

export function SignInPage() {
  const { t } = useTranslation();
  useDocumentTitle(t("login.title"));
  return (
    <div className="auth-page">
      <SignedInRedirect />
      <section className="auth-panel card auth-panel-clerk" aria-labelledby="login-heading">
        <h1 id="login-heading">{t("login.heading")}</h1>
        <p>{t("login.lead")}</p>
        <SignIn routing="path" path="/login" signUpUrl="/register" />
      </section>
    </div>
  );
}

export function SignUpPage() {
  const { t } = useTranslation();
  useDocumentTitle(t("register.title"));
  return (
    <div className="auth-page">
      <SignedInRedirect />
      <section className="auth-panel card auth-panel-clerk" aria-labelledby="register-heading">
        <h1 id="register-heading">{t("register.heading")}</h1>
        <p>{t("register.lead")}</p>
        <SignUp routing="path" path="/register" signInUrl="/login" />
      </section>
    </div>
  );
}

/**
 * Sign-in and security settings (e-mail, password, linked accounts, sessions, second factor).
 * Its own page routes by path; inside the second-factor prompt it routes by hash.
 */
export function SecurityPanel({ routing = "path" }: { routing?: "path" | "hash" }) {
  const { t } = useTranslation();
  // In the second-factor prompt, open Clerk's settings on their "Security" tab (two-step verification).
  const [ready, setReady] = useState(routing === "path");
  useLayoutEffect(() => {
    if (routing !== "hash") return;
    if (!window.location.hash) window.history.replaceState(window.history.state, "", `${window.location.pathname}${window.location.search}#/security`);
    setReady(true);
  }, [routing]);
  return (
    <section className="card account-card account-security" aria-labelledby="security-heading">
      <h2 id="security-heading"><KeyRound size={19} aria-hidden="true" />{t("account.securityTitle")}</h2>
      <p>{t("account.securityLead")}</p>
      {routing === "path" ? <UserProfile routing="path" path="/account/security" /> : ready && <UserProfile routing="hash" />}
    </section>
  );
}

/**
 * Recruiters (decision D11): no data before a second factor is verified in the session. Without
 * one enrolled, Clerk's security section enrols it; then Clerk's reverification asks for a code.
 */
export function SecondFactorPrompt() {
  const { t } = useTranslation();
  const errorText = useErrorText();
  const { user } = useUser();
  const { confirmSecondFactor } = useAuth();
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<{ text: string; tone: "info" | "warning" | "error" } | null>(null);
  // An authenticator app (TOTP), as the backend requires; backup codes alone do not count.
  const enrolled = Boolean(user?.totpEnabled);

  async function confirm() {
    setBusy(true);
    setNotice(null);
    try {
      const account = await confirmSecondFactor();
      if (account?.mfa.required && !account.mfa.verified) setNotice({ text: t("mfa.stillPending"), tone: "warning" });
    } catch (error) {
      setNotice(error instanceof ReverificationCancelled ? { text: t("mfa.cancelled"), tone: "info" } : errorText(error));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="account-grid">
      <section className="card account-card" aria-labelledby="mfa-heading">
        <span className="eyebrow">{t("mfa.eyebrow")}</span>
        <h2 id="mfa-heading"><ShieldCheck size={19} aria-hidden="true" />{enrolled ? t("mfa.verify.heading") : t("mfa.enroll.heading")}</h2>
        <p>{t("mfa.lead")}</p>
        <p>{enrolled ? t("mfa.verify.body") : t("mfa.enroll.body")}</p>
        {notice && <Notice tone={notice.tone}>{notice.text}</Notice>}
        {enrolled && (
          <button type="button" className="button primary" disabled={busy} onClick={() => void confirm()}>{t("mfa.verify.submit")}</button>
        )}
      </section>
      {!enrolled && <SecurityPanel routing="hash" />}
    </div>
  );
}
