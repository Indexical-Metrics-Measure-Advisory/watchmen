import { afterEach, describe, expect, it, vi } from 'vitest';
import { authService } from '@/services/authService';

vi.mock('@/utils/apiConfig', () => ({
  API_BASE_URL: 'http://api',
  WATCHMEN_API_BASE_URL: 'http://core',
}));

const issuedToken = {
  accessToken: 'jwt-1',
  tokenType: 'bearer',
  role: 'admin',
  tenantId: '1',
  accountName: 'alice',
};

const stubFetch = (response: object) => {
  const fetchMock = vi.fn().mockResolvedValue(response);
  vi.stubGlobal('fetch', fetchMock);
  return fetchMock;
};

describe('authService SSO token exchange', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('posts the SAML2 response to the exchange endpoint as JSON', async () => {
    const fetchMock = stubFetch({ ok: true, json: async () => issuedToken });

    const token = await authService.exchangeSaml2Token({ data: 'PHNhbWw+', relayState: null, algorithm: null, signature: null });

    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe('http://core/token/exchange-saml');
    expect(init.method).toBe('POST');
    expect(init.headers['Content-Type']).toBe('application/json');
    expect(JSON.parse(init.body)).toEqual({ data: 'PHNhbWw+', relayState: null, algorithm: null, signature: null });
    expect(token.accountName).toBe('alice');
  });

  it('posts the OIDC code and query string to the exchange endpoint', async () => {
    const fetchMock = stubFetch({ ok: true, json: async () => issuedToken });

    await authService.exchangeOidcToken({ code: 'abc', params: 'code=abc&state=s-1' });

    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe('http://core/token/exchange-oidc');
    expect(JSON.parse(init.body)).toEqual({ code: 'abc', params: 'code=abc&state=s-1' });
  });

  it('raises the reason given by the backend when the exchange is rejected', async () => {
    stubFetch({ ok: false, status: 401, json: async () => ({ detail: 'Invalid signature' }) });

    await expect(authService.exchangeSaml2Token({ data: 'x', relayState: null, algorithm: null, signature: null }))
      .rejects.toThrow('Invalid signature');
  });

  it('falls back to a generic message when the backend gives no reason', async () => {
    stubFetch({
      ok: false,
      status: 404,
      json: async () => {
        throw new Error('not json');
      },
    });

    await expect(authService.exchangeOidcToken({ code: 'abc', params: 'code=abc' }))
      .rejects.toThrow('Sign-in failed (404)');
  });
});
