import { createContext, useContext, useMemo } from "react";
import type { ReactNode } from "react";
import { AuthApiError } from "./api";
import type { Account, OnboardingInput } from "./api";

/**
 * The account state of the public and account pages (ADR 0001). Clerk says who is signed in;
 * our backend says what that person is here:
 * - `onboarding`: signed in with Clerk, no local account yet (role, terms and consents to choose);
 * - `authenticated`: the local account, with its role and the second-factor state of the session.
 */
export type AuthState =
  | { status: "loading" }
  | { status: "anonymous" }
  | { status: "onboarding" }
  | { status: "authenticated"; account: Account }
  | { status: "unavailable"; error: AuthApiError };

export interface AuthContextValue {
  state: AuthState;
  logout: () => Promise<void>;
  /** Creates the local account (role, terms, consents) for the signed-in Clerk user. */
  completeOnboarding: (input: OnboardingInput) => Promise<Account>;
  /** Deletes the account here and in Clerk; Clerk first asks the person to confirm who they are if needed. */
  deleteAccount: () => Promise<void>;
  /** Recruiters: asks Clerk for the second factor (reverification), then reloads the account. */
  confirmSecondFactor: () => Promise<Account | null>;
  setAccount: (account: Account) => void;
  refresh: () => Promise<void>;
}

export const AuthContext = createContext<AuthContextValue | null>(null);

/** The person closed Clerk's identity confirmation: nothing was done. */
export class ReverificationCancelled extends Error {
  constructor() {
    super("Identity confirmation cancelled.");
    this.name = "ReverificationCancelled";
  }
}

/** Shown once on the home page after leaving the account area (kept in memory, never stored). */
export type ExitNotice = "signed_out" | "deleted";
let exitNotice: ExitNotice | null = null;

export function noteExit(notice: ExitNotice) {
  exitNotice = notice;
}

export function peekExitNotice(): ExitNotice | null {
  return exitNotice;
}

export function clearExitNotice() {
  exitNotice = null;
}

const NOT_CONFIGURED = new AuthApiError(503, "service_not_configured", "Accounts are not configured on this server.");

/** Without Clerk's publishable key the account area is unavailable; the demo keeps working. */
export function UnconfiguredAuthProvider({ children }: { children: ReactNode }) {
  const value = useMemo<AuthContextValue>(() => {
    const refuse = () => Promise.reject(NOT_CONFIGURED);
    return {
      state: { status: "unavailable", error: NOT_CONFIGURED },
      logout: async () => undefined,
      completeOnboarding: refuse,
      deleteAccount: refuse,
      confirmSecondFactor: refuse,
      setAccount: () => undefined,
      refresh: async () => undefined,
    };
  }, []);
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const value = useContext(AuthContext);
  if (!value) throw new Error("useAuth must be used inside an auth provider.");
  return value;
}
