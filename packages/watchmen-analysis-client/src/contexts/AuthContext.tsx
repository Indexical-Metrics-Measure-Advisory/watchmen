
import React, { createContext, useContext, useState, useEffect, ReactNode } from 'react';
import { useNavigate, useLocation } from 'react-router-dom';
import { authService, User, Token, LoginCredentials, LoginConfiguration, SSOTypes, AccountUnavailableError } from '@/services/authService';
import { clearMetricsCache } from '@/services/metricsManagementService';
import { isConsoleAllowedPath, isConsoleUser, isAdmin } from '@/utils/userRole';
import { setUnauthorizedHandler } from '@/utils/apiConfig';
import { isAuthPage, rememberReturnPath } from '@/utils/authNavigation';
import { buildOidcExchangeRequest, buildSaml2ExchangeRequest, type SsoProvider } from '@/utils/ssoCallback';

interface AuthContextType {
  user: User | null;
  token: string | null;
  loginConfig: LoginConfiguration | null;
  login: (credentials: LoginCredentials) => Promise<void>;
  /** Finishes a SAML2 / OIDC sign-in with the parameters the identity provider sent back to the callback page. */
  completeSsoLogin: (provider: SsoProvider, params: URLSearchParams) => Promise<void>;
  logout: () => void;
  isLoading: boolean;
  isConsoleUser: boolean;
  isAdmin: boolean;
  loadLoginConfiguration: () => Promise<void>;
  handleSSOLogin: (url: string) => Promise<void>;
}

const AuthContext = createContext<AuthContextType | undefined>(undefined);

export const useAuth = () => {
  const context = useContext(AuthContext);
  if (context === undefined) {
    throw new Error('useAuth must be used within an AuthProvider');
  }
  return context;
};

interface AuthProviderProps {
  children: ReactNode;
}

export const AuthProvider: React.FC<AuthProviderProps> = ({ children }) => {
  const navigate = useNavigate();
  const location = useLocation();
  const [user, setUser] = useState<User | null>(null);
  const [token, setToken] = useState<string | null>(null);
  const [loginConfig, setLoginConfig] = useState<LoginConfiguration | null>(null);
  const [isLoading, setIsLoading] = useState(true);

  useEffect(() => {
    initializeAuth();
  }, []);

  // Any API call answering 401 means the token is no longer valid:
  // drop the session and bounce to the login page, remembering the page to return to.
  // The pages of the sign-in flow are left alone: sending a callback page to /login would
  // restart the SSO redirect while its sign-in is still being completed.
  useEffect(() => {
    setUnauthorizedHandler(() => {
      authService.clearStoredAuth();
      setUser(null);
      setToken(null);
      if (!isAuthPage(location.pathname)) {
        rememberReturnPath(`${location.pathname}${location.search}${location.hash}`);
        navigate('/login', { replace: true });
      }
    });
    return () => setUnauthorizedHandler(null);
  }, [navigate, location.pathname, location.search, location.hash]);

  // Not signed in: go to the login page and remember where the visitor was heading,
  // so a sign-in (password or SSO) brings him back there.
  useEffect(() => {
    if (!isLoading && !user && !isAuthPage(location.pathname) && !location.pathname.startsWith('/share/analysis/')) {
      rememberReturnPath(`${location.pathname}${location.search}${location.hash}`);
      navigate('/login');
    }
  }, [isLoading, user, location.pathname, location.search, location.hash, navigate]);

  // Console users are restricted to the metrics section; keep them on allowed routes.
  const isConsole = isConsoleUser(user);

  useEffect(() => {
    if (!isLoading && user && isConsole && !isConsoleAllowedPath(location.pathname)) {
      navigate('/');
    }
  }, [isLoading, user, isConsole, location.pathname, navigate]);

  const initializeAuth = async () => {
    setIsLoading(true);
    try {
      // Load login configuration
      await loadLoginConfiguration();

      // Check if user is already logged in
      const storedToken = authService.getStoredToken();

      if (storedToken) {
        try {
          // Validate the stored token and get user info
          const userData = await authService.exchangeUser(storedToken);
          if (userData) {
            setUser(userData);
            setToken(storedToken);
          } else {
            // Token is invalid, clear stored auth
            authService.clearStoredAuth();
          }
        } catch (error) {
          console.error('Error validating stored token:', error);
          authService.clearStoredAuth();
        }
      }
    } catch (error) {
      console.error('Error initializing auth:', error);
    } finally {
      setIsLoading(false);
    }
  };

  const loadLoginConfiguration = async (): Promise<void> => {
    try {
      const config = await authService.loadLoginConfig();
      setLoginConfig(config);
    } catch (error) {
      console.error('Error loading login configuration:', error);
      // Fallback to DOLL method
      setLoginConfig({ method: SSOTypes.DOLL });
    }
  };

  // Shared by the password and the SSO sign-in: stores the token, then loads the account it belongs to.
  // A token whose account cannot be loaded is not a session, it is dropped instead of leaving the user half signed in.
  const establishSession = async (tokenData: Token): Promise<void> => {
    // Drop any data cached under the previous account before switching identity.
    clearMetricsCache();

    authService.storeToken(tokenData);

    let userData: User | null = null;
    try {
      userData = await authService.exchangeUser(tokenData.accessToken);
    } catch (error) {
      console.error('Error loading the signed-in user:', error);
    }
    if (!userData) {
      authService.clearStoredAuth();
      setUser(null);
      setToken(null);
      throw new AccountUnavailableError();
    }

    localStorage.setItem('user', JSON.stringify(userData));
    setToken(tokenData.accessToken);
    setUser(userData);
  };

  const login = async (credentials: LoginCredentials): Promise<void> => {
    setIsLoading(true);
    try {
      const tokenData: Token = await authService.loginWithCredentials(credentials);
      await establishSession(tokenData);
    } catch (error) {
      console.error('Login error:', error);
      throw error;
    } finally {
      setIsLoading(false);
    }
  };

  // Rejections surface as exceptions and are reported by the callback page.
  const completeSsoLogin = async (provider: SsoProvider, params: URLSearchParams): Promise<void> => {
    const tokenData = provider === 'saml2'
      ? await authService.exchangeSaml2Token(buildSaml2ExchangeRequest(params))
      : await authService.exchangeOidcToken(buildOidcExchangeRequest(params));
    await establishSession(tokenData);
  };

  const handleSSOLogin = async (url: string): Promise<void> => {
    try {
      await authService.handleSSORedirect(url);
    } catch (error) {
      console.error('SSO login error:', error);
      throw error;
    }
  };

  const logout = () => {
    setUser(null);
    setToken(null);
    clearMetricsCache();
    authService.clearStoredAuth();
  };

  const value: AuthContextType = {
    user,
    token,
    loginConfig,
    login,
    completeSsoLogin,
    logout,
    isLoading,
    isConsoleUser: isConsole,
    isAdmin: isAdmin(user),
    loadLoginConfiguration,
    handleSSOLogin
  };

  return (
    <AuthContext.Provider value={value}>
      {children}
    </AuthContext.Provider>
  );
};
