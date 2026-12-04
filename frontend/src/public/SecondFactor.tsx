import { useId, useState } from "react";
import type { FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { ExternalLink, KeyRound, ShieldCheck } from "lucide-react";
import { AuthApiError, authApi } from "../auth/api";
import type { Account, MfaSetup } from "../auth/api";
import { Notice, useErrorText } from "./shared";

type Failure = { text: string; tone: "warning" | "error" } | null;

/** The secret in groups of four characters, easier to type into an authenticator app. */
function grouped(secret: string): string {
  return secret.match(/.{1,4}/g)?.join(" ") ?? secret;
}

/**
 * Second factor (phase 11): a recruiter's session reaches no data before it is confirmed.
 * First sign-in: enrolment (key, first code, recovery codes shown once); then a code per session.
 */
export function SecondFactor({ account, onVerified }: { account: Account; onVerified: (account: Account) => void }) {
  const { t } = useTranslation();
  const errorText = useErrorText();
  const codeId = useId();
  const [setup, setSetup] = useState<MfaSetup | null>(null);
  const [code, setCode] = useState("");
  const [recovery, setRecovery] = useState<{ account: Account; codes: string[] } | null>(null);
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<Failure>(null);
  const enrolling = !account.mfa.enabled;

  function explain(error: unknown) {
    if (error instanceof AuthApiError && error.code === "invalid_mfa_code") setFailure({ text: t("mfa.invalid"), tone: "warning" });
    else setFailure(errorText(error));
  }

  async function start() {
    setBusy(true);
    setFailure(null);
    try {
      setSetup(await authApi.mfaSetup());
    } catch (error) {
      explain(error);
    } finally {
      setBusy(false);
    }
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setFailure(null);
    try {
      if (enrolling) {
        const done = await authApi.mfaEnable(code);
        setRecovery({ account: done.account, codes: done.recoveryCodes });
      } else {
        onVerified(await authApi.mfaVerify(code));
      }
    } catch (error) {
      explain(error);
      setCode("");
    } finally {
      setBusy(false);
    }
  }

  const codeField = (
    <div className="auth-field">
      <label htmlFor={codeId}>{t("mfa.codeLabel")}</label>
      <input
        id={codeId}
        dir="ltr"
        className="mfa-code"
        value={code}
        onChange={(event) => setCode(event.target.value)}
        autoComplete="one-time-code"
        inputMode={enrolling ? "numeric" : "text"}
        maxLength={20}
        required
        aria-describedby={`${codeId}-hint`}
      />
      <p id={`${codeId}-hint`} className="auth-hint">{enrolling ? t("mfa.enroll.stepCode") : t("mfa.codeHint")}</p>
    </div>
  );

  return (
    <section className="card account-card mfa-card" aria-labelledby="mfa-title">
      <span className="eyebrow"><ShieldCheck size={14} aria-hidden="true" />{t("mfa.eyebrow")}</span>
      <h2 id="mfa-title">{recovery ? t("mfa.recovery.heading") : enrolling ? t("mfa.enroll.heading") : t("mfa.verify.heading")}</h2>
      {recovery ? (
        <>
          <p>{t("mfa.recovery.body")}</p>
          <ul className="mfa-recovery" aria-label={t("mfa.recovery.listLabel")} dir="ltr">
            {recovery.codes.map((item) => <li key={item}><code>{item}</code></li>)}
          </ul>
          <button type="button" className="button primary" onClick={() => onVerified(recovery.account)}>{t("mfa.recovery.done")}</button>
        </>
      ) : enrolling && !setup ? (
        <>
          <p>{t("mfa.lead")}</p>
          <p className="subtle">{t("mfa.enroll.body")}</p>
          {failure && <Notice tone={failure.tone}>{failure.text}</Notice>}
          <button type="button" className="button primary" disabled={busy} onClick={() => void start()}><KeyRound size={16} aria-hidden="true" />{t("mfa.enroll.start")}</button>
        </>
      ) : (
        <form className="auth-form" onSubmit={(event) => void submit(event)}>
          {enrolling && setup ? (
            <>
              <p>{t("mfa.enroll.stepKey")}</p>
              <div className="mfa-secret">
                <span className="subtle">{t("mfa.enroll.keyLabel")}</span>
                <code dir="ltr" data-secret={setup.secret}>{grouped(setup.secret)}</code>
                <a href={setup.otpauth_uri} className="button ghost"><ExternalLink size={15} aria-hidden="true" />{t("mfa.enroll.openApp")}</a>
              </div>
            </>
          ) : (
            <p>{t("mfa.verify.body")}</p>
          )}
          {codeField}
          {failure && <Notice tone={failure.tone}>{failure.text}</Notice>}
          <button type="submit" className="button primary" disabled={busy || !code.trim()}>{enrolling ? t("mfa.enroll.submit") : t("mfa.verify.submit")}</button>
        </form>
      )}
    </section>
  );
}
