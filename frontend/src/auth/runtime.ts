/**
 * Runtime configuration of the account area, served by nginx from the environment at container
 * start (/runtime-config.json): one image for every environment, no key baked into the bundle.
 * During `vite dev`, VITE_CLERK_PUBLISHABLE_KEY can stand in for it.
 */
export interface RuntimeConfig {
  clerkPublishableKey: string | null;
}

let pending: Promise<RuntimeConfig> | null = null;

function valid(key: unknown): key is string {
  return typeof key === "string" && /^pk_(test|live)_[A-Za-z0-9+/=_-]+$/.test(key);
}

export function loadRuntimeConfig(): Promise<RuntimeConfig> {
  pending ??= (async () => {
    try {
      const response = await fetch("/runtime-config.json", { headers: { Accept: "application/json" }, cache: "no-store" });
      if (response.ok) {
        const data = (await response.json()) as { clerkPublishableKey?: unknown };
        if (valid(data.clerkPublishableKey)) return { clerkPublishableKey: data.clerkPublishableKey };
      }
    } catch {
      /* Not served (vite dev, tests): fall back to the build-time variable below. */
    }
    const fallback: unknown = import.meta.env.VITE_CLERK_PUBLISHABLE_KEY;
    return { clerkPublishableKey: valid(fallback) ? fallback : null };
  })();
  return pending;
}
