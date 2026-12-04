import { API_BASE_URL, WATCHMEN_API_BASE_URL } from '@/utils/apiConfig';
import type { OidcExchangeRequest, Saml2ExchangeRequest } from '@/utils/ssoCallback';

// Types based on the backend models
export enum SSOTypes {
  DOLL = 'doll',
  SAML2 = 'saml2',
  OIDC = 'oidc'
}

export interface LoginConfiguration {
  method: SSOTypes;
  url?: string;
}

export interface Token {
  accessToken: string;
  tokenType: string;
  role: string;
  tenantId: string;
}

export interface User {
  userId: string;
  name: string;
  email?: string;
  role: string;
  tenantId: string;
  isActive: boolean;
}

export interface LoginCredentials {
  username: string;
  password: string;
}

/** Token issued for a SAML2 / OIDC sign-in; carries the name the identity provider reported as well. */
export interface SsoToken extends Token {
  accountName?: string | null;
}

/** The token was accepted, but the account it belongs to could not be loaded. Not a usable session. */
export class AccountUnavailableError extends Error {
  constructor() {
    super('The account of the signed-in user could not be loaded.');
    this.name = 'AccountUnavailableError';
  }
}



class AuthService {
  private baseUrl: string;

  constructor() {
    this.baseUrl = WATCHMEN_API_BASE_URL;
  }

  /**
   * Load login configuration to determine authentication method
   * Corresponds to: GET /auth/config
   */
  async loadLoginConfig(): Promise<LoginConfiguration> {
    try {
      const response = await fetch(`${this.baseUrl}/auth/config`, {
        method: 'GET',
        headers: {
          'Content-Type': 'application/json',
        },
      });

      if (!response.ok) {
        throw new Error(`Failed to load login configuration: ${response.statusText}`);
      }

      return await response.json();
    } catch (error) {
      console.error('Error loading login configuration:', error);
      // Fallback to DOLL method if config fails
      return { method: SSOTypes.DOLL };
    }
  }

  /**
   * Login with username and password
   * Corresponds to: POST /login
   */
  async loginWithCredentials(credentials: LoginCredentials): Promise<Token> {
    try {
      // Create form data as expected by OAuth2PasswordRequestForm
      const formData = new FormData();
      formData.append('username', credentials.username);
      formData.append('password', credentials.password);
      

      const response = await fetch(`${this.baseUrl}/login`, {
        method: 'POST',
        body: formData,
      });

      if (!response.ok) {
        const errorData = await response.json().catch(() => ({}));
        throw new Error(errorData.detail || 'Login failed');
      }

      return await response.json();
    } catch (error) {
      console.error('Error during login:', error);
      throw error;
    }
  }

  /**
   * Validate JWT token
   * Corresponds to: GET /token/validate/jwt
   */
  async validateJwtToken(token: string): Promise<User> {
    try {
      const response = await fetch(`${this.baseUrl}/token/validate/jwt?token=${encodeURIComponent(token)}`, {
        method: 'GET',
        headers: {
          'Content-Type': 'application/json',
          'Authorization': `Bearer ${token}`,
        },
      });

      if (!response.ok) {
        throw new Error(`Token validation failed: ${response.statusText}`);
      }

      return await response.json();
    } catch (error) {
      console.error('Error validating token:', error);
      throw error;
    }
  }

  /**
   * Exchange token for user information
   * Corresponds to: GET /token/exchange-user
   */
  async exchangeUser(token: string): Promise<User | null> {
    try {
      const response = await fetch(`${this.baseUrl}/token/exchange-user`, {
        method: 'GET',
        headers: {
          'Content-Type': 'application/json',
          'Authorization': `Bearer ${token}`,
        },
      });

      if (!response.ok) {
        if (response.status === 401) {
          return null; // Token is invalid or expired
        }
        throw new Error(`Failed to exchange user: ${response.statusText}`);
      }

      return await response.json();
    } catch (error) {
      console.error('Error exchanging user:', error);
      throw error;
    }
  }

  /**
   * Leave for the identity provider. `replace` keeps the login page out of the history,
   * so coming back from the provider does not trigger the redirect a second time.
   */
  async handleSSORedirect(url: string): Promise<void> {
    window.location.replace(url);
  }

  /**
   * Exchange the SAML2 response delivered to the callback page for a token
   * Corresponds to: POST /token/exchange-saml
   */
  async exchangeSaml2Token(request: Saml2ExchangeRequest): Promise<SsoToken> {
    return this.exchangeSsoToken('/token/exchange-saml', request);
  }

  /**
   * Exchange the authorization code delivered to the callback page for a token
   * Corresponds to: POST /token/exchange-oidc
   */
  async exchangeOidcToken(request: OidcExchangeRequest): Promise<SsoToken> {
    return this.exchangeSsoToken('/token/exchange-oidc', request);
  }

  // plain fetch on purpose: a rejected exchange answers 401, and the shared response helper
  // (checkResponse) turns any 401 into a forced logout, which would restart the SSO redirect
  private async exchangeSsoToken(path: string, request: object): Promise<SsoToken> {
    const response = await fetch(`${this.baseUrl}${path}`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
      },
      body: JSON.stringify(request),
    });

    if (!response.ok) {
      const errorData = await response.json().catch(() => ({}));
      throw new Error(errorData.detail || `Sign-in failed (${response.status})`);
    }

    return await response.json();
  }

  /**
   * Store token in localStorage
   */
  storeToken(token: Token): void {
    localStorage.setItem('authToken', token.accessToken);
    localStorage.setItem('tokenType', token.tokenType);
    localStorage.setItem('userRole', token.role);
    localStorage.setItem('tenantId', token.tenantId);
  }

  /**
   * Get stored token from localStorage
   */
  getStoredToken(): string | null {
    return localStorage.getItem('authToken');
  }

  /**
   * Clear stored authentication data
   */
  clearStoredAuth(): void {
    localStorage.removeItem('authToken');
    localStorage.removeItem('tokenType');
    localStorage.removeItem('userRole');
    localStorage.removeItem('tenantId');
    localStorage.removeItem('user');
  }

  /**
   * Check if user is authenticated
   */
  isAuthenticated(): boolean {
    const token = this.getStoredToken();
    return !!token;
  }
}

// Export singleton instance
export const authService = new AuthService();