/**
 * A claim link waiting for the person to sign up or sign in (decision A2, ADR 0001). Kept in
 * memory only: never stored in the browser and never part of a URL sent to Clerk. A redirect
 * through Google loses it; the person then reopens the link from the e-mail.
 */
let pending: string | null = null;

export function rememberClaim(token: string) {
  pending = token;
}

export function pendingClaimPath(): string | null {
  return pending ? `/claim?token=${encodeURIComponent(pending)}` : null;
}

export function forgetClaim() {
  pending = null;
}
