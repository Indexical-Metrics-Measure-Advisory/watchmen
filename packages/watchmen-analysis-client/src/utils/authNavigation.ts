// Pages that belong to the sign-in flow itself, and where to bring the user back to once he has signed in.
// Both the password and the SAML2 / OIDC sign-in rely on this: the SSO round trip leaves the app entirely,
// so the page the user came from has to be kept in sessionStorage, which lives as long as the tab.

export const LOGIN_PATH = '/login';

const AUTH_PAGES = [LOGIN_PATH, '/saml/callback', '/oidc/callback'];

const RETURN_PATH_KEY = 'watchmen_analysis_return_path';

/** True for the pages of the sign-in flow itself. They are never a destination to return to, and an unauthenticated visitor is allowed on them. */
export const isAuthPage = (pathname: string): boolean => AUTH_PAGES.includes(pathname);

/**
 * Keeps in-app relative paths only. Absolute urls and protocol-relative forms such as `//host` are rejected,
 * so a tampered value can never send the user to another site.
 */
export const sanitizeReturnPath = (path: string | null | undefined): string => {
  if (!path || !path.startsWith('/') || path.startsWith('//') || path.startsWith('/\\')) {
    return '/';
  }
  const pathname = path.split(/[?#]/, 1)[0];
  return isAuthPage(pathname) ? '/' : path;
};

/** Remembers where the user was when he was sent to the login page. The latest value wins. */
export const rememberReturnPath = (path: string): void => {
  try {
    sessionStorage.setItem(RETURN_PATH_KEY, sanitizeReturnPath(path));
  } catch {
    // storage unavailable: the user simply lands on the home page after signing in
  }
};

/** Returns the remembered path and forgets it, so a return path is used at most once. */
export const takeReturnPath = (): string => {
  try {
    const path = sanitizeReturnPath(sessionStorage.getItem(RETURN_PATH_KEY));
    sessionStorage.removeItem(RETURN_PATH_KEY);
    return path;
  } catch {
    return '/';
  }
};
