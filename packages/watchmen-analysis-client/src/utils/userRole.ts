import { User } from '@/services/authService';
import { isAuthPage } from '@/utils/authNavigation';

/**
 * Console users (backend role `console`) work in a restricted mode: they only
 * see the metrics section (analysis / lineage / management) and published
 * metrics only; every mutating action is hidden.
 */
export const isConsoleUser = (user: Pick<User, 'role'> | null | undefined): boolean =>
  user?.role?.toLowerCase() === 'console';

/**
 * Admin-only areas (materialization / runs / compute flow) are reserved for the
 * backend roles `admin` and `superadmin`; console users and plain users never see them.
 */
export const isAdmin = (user: Pick<User, 'role'> | null | undefined): boolean => {
  const role = user?.role?.toLowerCase();
  return role === 'admin' || role === 'superadmin';
};

// Paths a console user may open; anything else is redirected to the metrics analysis home.
const CONSOLE_ALLOWED_PATHS = ['/', '/metrics/bi-analysis', '/metrics/tree', '/metrics/lineage', '/metrics/management', '/metrics/alert-configuration'];

export const isConsoleAllowedPath = (pathname: string): boolean => {
  // the pages of the sign-in flow (login and the SSO callbacks) must stay reachable while the user is still being loaded
  if (isAuthPage(pathname) || pathname.startsWith('/share/analysis/')) {
    return true;
  }
  return CONSOLE_ALLOWED_PATHS.some((path) => pathname === path || pathname.startsWith(`${path}/`));
};
