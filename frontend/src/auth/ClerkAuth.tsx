import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { ReactNode } from "react";
import { useAuth as useClerkAuth, useClerk, useReverification } from "@clerk/react";
import { isReverificationCancelledError } from "@clerk/react/errors";
import { AuthApiError, authApi, setTokenProvider } from "./api";
import type { Account, OnboardingInput } from "./api";
import { AuthContext, ReverificationCancelled, noteExit } from "./AuthContext";
import type { AuthContextValue, AuthState } from "./AuthContext";

/**
 * The account state with Clerk (ADR 0001), inside ClerkProvider (loaded on demand). Clerk's
 * session token goes with every /api/v2 request; the backend keeps roles, consents and the
 * recruiter second-factor rule. Reverification (Clerk's modal) is asked only when the backend
 * answers that a fresher factor is needed: account deletion, a recruiter's second factor.
 */
type Level = "first_factor" | "second_factor";

/** The answer shape Clerk's `useReverification` recognizes ("reverification-error"). */
function needsReverification(level: Level) {
  return { clerk_error: { type: "forbidden", reason: "reverification-error", metadata: { reverification: { level, afterMinutes: 10 } } } } as const;
}

function asApiError(error: unknown): AuthApiError {
  return error instanceof AuthApiError ? error : new AuthApiError(0, "network", "Network error");
}

export function ClerkAuthProvider({ children }: { children: ReactNode }) {
  const { isLoaded, isSignedIn, sessionId, getToken } = useClerkAuth();
  const clerk = useClerk();
  const [state, setState] = useState<AuthState>({ status: "loading" });
  const getTokenRef = useRef(getToken);
  getTokenRef.current = getToken;

  useEffect(() => {
    setTokenProvider((fresh) => getTokenRef.current(fresh ? { skipCache: true } : undefined));
    return () => setTokenProvider(null);
  }, []);

  const load = useCallback(async (fresh = false) => {
    try {
      const account = await authApi.me(fresh);
      setState({ status: "authenticated", account });
      return account;
    } catch (error) {
      const failure = asApiError(error);
      setState(failure.code === "onboarding_required" ? { status: "onboarding" } : { status: "unavailable", error: failure });
      return null;
    }
  }, []);

  useEffect(() => {
    if (!isLoaded) return;
    if (!isSignedIn) {
      setState({ status: "anonymous" });
      return;
    }
    setState({ status: "loading" });
    void load();
  }, [isLoaded, isSignedIn, sessionId, load]);

  const deleteWithReverification = useReverification(async () => {
    try {
      await authApi.deleteAccount();
      return "deleted" as const;
    } catch (error) {
      if (error instanceof AuthApiError && error.code === "reverification_required") return needsReverification("first_factor");
      throw error;
    }
  });

  const confirmWithReverification = useReverification(async () => {
    const account = await authApi.me(true);
    return account.mfa.required && !account.mfa.verified ? needsReverification("second_factor") : account;
  });

  const value = useMemo<AuthContextValue>(() => ({
    state,
    async logout() {
      noteExit("signed_out");
      await clerk.signOut({ redirectUrl: "/welcome" });
    },
    async completeOnboarding(input: OnboardingInput) {
      const account = await authApi.onboard(input);
      setState({ status: "authenticated", account });
      return account;
    },
    async deleteAccount() {
      try {
        const outcome = await deleteWithReverification();
        if (outcome !== "deleted") throw new AuthApiError(403, "reverification_required", "Confirm your identity again to continue.");
      } catch (error) {
        if (isReverificationCancelledError(error)) throw new ReverificationCancelled();
        throw error;
      }
      noteExit("deleted");
      // The Clerk user is already deleted by the backend: ending the local session may fail.
      await clerk.signOut({ redirectUrl: "/welcome" }).catch(() => undefined);
    },
    async confirmSecondFactor() {
      try {
        const result = await confirmWithReverification();
        const account = "clerk_error" in result ? await load(true) : result;
        if (account) setState({ status: "authenticated", account });
        return account;
      } catch (error) {
        if (isReverificationCancelledError(error)) throw new ReverificationCancelled();
        throw error;
      }
    },
    setAccount(account: Account) {
      setState({ status: "authenticated", account });
    },
    async refresh() {
      await load(true);
    },
  }), [state, clerk, load, deleteWithReverification, confirmWithReverification]);

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}
