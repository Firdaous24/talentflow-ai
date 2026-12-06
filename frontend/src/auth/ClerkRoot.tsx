import { useEffect, useMemo, useState } from "react";
import type { ReactNode } from "react";
import { useNavigate } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { ClerkProvider } from "@clerk/react";
import { Clerk } from "@clerk/clerk-js";
import { ui } from "@clerk/ui";
import { localizationFor } from "../i18n/clerk";
import { ClerkAuthProvider } from "./ClerkAuth";
import { tokenAppearance } from "./clerkAppearance";

/**
 * Clerk for the account area only (loaded on demand: the demo workbench never loads it).
 * clerk-js and its UI are bundled and served from our own origin, never from a CDN.
 */
export default function ClerkRoot({ publishableKey, children }: { publishableKey: string; children: ReactNode }) {
  const navigate = useNavigate();
  const { i18n } = useTranslation();
  const [theme, setTheme] = useState(document.documentElement.dataset.theme);
  useEffect(() => {
    const observer = new MutationObserver(() => setTheme(document.documentElement.dataset.theme));
    observer.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
    return () => observer.disconnect();
  }, []);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const appearance = useMemo(() => tokenAppearance(), [theme]);
  const localization = useMemo(() => localizationFor(i18n.language), [i18n.language]);
  return (
    <ClerkProvider
      publishableKey={publishableKey}
      Clerk={Clerk}
      ui={ui}
      appearance={appearance}
      localization={localization}
      routerPush={(to: string) => navigate(to)}
      routerReplace={(to: string) => navigate(to, { replace: true })}
      signInUrl="/login"
      signUpUrl="/register"
      signInFallbackRedirectUrl="/account"
      signUpFallbackRedirectUrl="/onboarding"
      afterSignOutUrl="/welcome"
    >
      <ClerkAuthProvider>{children}</ClerkAuthProvider>
    </ClerkProvider>
  );
}
