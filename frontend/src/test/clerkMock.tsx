/**
 * A stand-in for @clerk/react in tests (ADR 0001): nothing reaches Clerk. Tests drive it through
 * `fakeClerk`: who is signed in, whether a second factor is enrolled, and what the person does in
 * Clerk's reverification modal (confirm or cancel). Its components render markers only.
 */
import { useCallback, useRef, useSyncExternalStore } from "react";
import type { ReactNode } from "react";

type Level = "first_factor" | "second_factor" | "multi_factor";
interface State { signedIn: boolean; sessionId: string; twoFactorEnabled: boolean }

const initial: State = { signedIn: true, sessionId: "sess_test0001", twoFactorEnabled: false };
let state: State = { ...initial };
const listeners = new Set<() => void>();

function emit() {
  for (const listener of listeners) listener();
}

function update(next: Partial<State>) {
  state = { ...state, ...next };
  emit();
}

export const fakeClerk = {
  /** What happens in the reverification modal, and the levels it was asked for. */
  reverification: { outcome: "verified" as "verified" | "cancelled", levels: [] as Level[], onVerified: undefined as ((level: Level) => void) | undefined },
  signOuts: [] as unknown[],
  tokens: { fresh: 0 },
  reset() {
    state = { ...initial };
    this.reverification = { outcome: "verified", levels: [], onVerified: undefined };
    this.signOuts = [];
    this.tokens = { fresh: 0 };
    emit();
  },
  signIn(sessionId = "sess_test0002") {
    update({ signedIn: true, sessionId });
  },
  signOut() {
    update({ signedIn: false });
  },
  enrolSecondFactor() {
    update({ twoFactorEnabled: true });
  },
};

function useStore(): State {
  return useSyncExternalStore((listener) => {
    listeners.add(listener);
    return () => listeners.delete(listener);
  }, () => state);
}

export function ClerkProvider({ children }: { children: ReactNode }) {
  return <>{children}</>;
}

export function useAuth() {
  const current = useStore();
  const getToken = useCallback(async (options?: { skipCache?: boolean }) => {
    if (options?.skipCache) fakeClerk.tokens.fresh += 1;
    return state.signedIn ? "test-session-token" : null;
  }, []);
  return { isLoaded: true, isSignedIn: current.signedIn, sessionId: current.signedIn ? current.sessionId : null, getToken };
}

export function useClerk() {
  return {
    async signOut(options?: unknown) {
      fakeClerk.signOuts.push(options);
      update({ signedIn: false });
    },
  };
}

export function useUser() {
  const current = useStore();
  return { isLoaded: true, isSignedIn: current.signedIn, user: current.signedIn ? { totpEnabled: current.twoFactorEnabled, twoFactorEnabled: current.twoFactorEnabled } : null };
}

type Hint = { clerk_error: { reason: string; metadata: { reverification: { level: Level } } } };
const isHint = (value: unknown): value is Hint => Boolean(value && typeof value === "object" && "clerk_error" in value && (value as Hint).clerk_error.reason === "reverification-error");

class CancelledError extends Error {
  code = "reverification_cancelled";
}

export function isReverificationCancelledError(error: unknown) {
  return error instanceof CancelledError;
}

/** Like Clerk's: a reverification hint opens the modal, then the fetcher runs once more. */
export function useReverification<Args extends unknown[], Result>(fetcher: (...args: Args) => Promise<Result>) {
  const latest = useRef(fetcher);
  latest.current = fetcher;
  return useCallback(async (...args: Args) => {
    let result = await latest.current(...args);
    if (isHint(result)) {
      const level = result.clerk_error.metadata.reverification.level;
      fakeClerk.reverification.levels.push(level);
      if (fakeClerk.reverification.outcome === "cancelled") throw new CancelledError("User cancelled attempted verification");
      fakeClerk.reverification.onVerified?.(level);
      result = await latest.current(...args);
    }
    return result;
  }, []);
}

export function SignIn() {
  return <div data-testid="clerk-sign-in" />;
}

export function SignUp() {
  return <div data-testid="clerk-sign-up" />;
}

export function UserProfile({ routing }: { routing?: string }) {
  return <div data-testid="clerk-user-profile" data-routing={routing} />;
}
