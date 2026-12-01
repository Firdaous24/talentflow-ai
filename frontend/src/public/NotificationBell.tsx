import { useEffect, useState } from "react";
import { NavLink, useLocation } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { Bell } from "lucide-react";
import { authApi } from "../auth/api";

/** Same-page signal, so the unread count follows reads and deletions without polling. */
const CHANGED = "talentflow:notifications-changed";
export const notificationsChanged = () => window.dispatchEvent(new Event(CHANGED));

/**
 * Link to the in-app notifications, with the unread count in its accessible name.
 * Refreshed on navigation; nothing is stored in the browser and no timer runs.
 */
export function NotificationBell() {
  const { t } = useTranslation();
  const { pathname } = useLocation();
  const [unread, setUnread] = useState(0);

  useEffect(() => {
    let active = true;
    const load = () => {
      authApi.notifications().then((value) => active && setUnread(value.unread)).catch(() => undefined);
    };
    load();
    window.addEventListener(CHANGED, load);
    return () => {
      active = false;
      window.removeEventListener(CHANGED, load);
    };
  }, [pathname]);

  return (
    <NavLink to="/account/notifications" className="button ghost notification-bell" aria-label={unread ? t("notifications.bellUnread", { count: unread }) : t("notifications.bell")}>
      <Bell size={16} aria-hidden="true" />
      <span aria-hidden="true">{t("notifications.bell")}</span>
      {unread > 0 && <span className="notification-count" aria-hidden="true">{unread}</span>}
    </NavLink>
  );
}
