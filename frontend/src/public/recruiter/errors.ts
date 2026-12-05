import { useTranslation } from "react-i18next";
import { AuthApiError } from "../../auth/api";
import type { Failure } from "../candidate/shared";

/** Maps an API error code to a translated message of the recruiter space. */
export function useRecruiterError() {
  const { t, i18n } = useTranslation();
  return (error: unknown): Failure => {
    if (error instanceof AuthApiError) {
      for (const space of ["recruiter.errors", "applications.errors", "candidate.errors", "common.errors.codes"]) {
        if (i18n.exists(`${space}.${error.code}`)) return { text: t(`${space}.${error.code}`), tone: error.status >= 500 ? "error" : "warning" };
      }
      if (error.code === "too_many_attempts") return { text: t("common.errors.tooMany", { seconds: error.retryAfter ?? 60 }), tone: "warning" };
      if (error.code === "validation_error") return { text: t("common.errors.validation"), tone: "warning" };
      if (error.code === "network") return { text: t("common.errors.network"), tone: "error" };
    }
    return { text: t("common.errors.generic"), tone: "error" };
  };
}
