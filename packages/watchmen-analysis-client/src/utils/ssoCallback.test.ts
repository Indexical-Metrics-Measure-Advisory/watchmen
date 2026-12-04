import { describe, expect, it } from 'vitest';
import {
  buildOidcExchangeRequest,
  buildSaml2ExchangeRequest,
  InvalidSsoCallbackError,
} from '@/utils/ssoCallback';

describe('buildSaml2ExchangeRequest', () => {
  it('maps the callback parameters onto the exchange body', () => {
    const request = buildSaml2ExchangeRequest(new URLSearchParams(
      'SAMLResponse=PHNhbWw%2B&RelayState=home&SigAlg=rsa-sha256&Signature=abc%3D',
    ));

    expect(request).toEqual({
      data: 'PHNhbWw+',
      relayState: 'home',
      algorithm: 'rsa-sha256',
      signature: 'abc=',
    });
  });

  it('sends null for the optional parameters when the provider omitted them', () => {
    expect(buildSaml2ExchangeRequest(new URLSearchParams('SAMLResponse=PHNhbWw%2B'))).toEqual({
      data: 'PHNhbWw+',
      relayState: null,
      algorithm: null,
      signature: null,
    });
  });

  it('rejects a callback without a SAML response', () => {
    expect(() => buildSaml2ExchangeRequest(new URLSearchParams('RelayState=home'))).toThrow(InvalidSsoCallbackError);
  });
});

describe('buildOidcExchangeRequest', () => {
  it('sends the code together with the whole query string', () => {
    const request = buildOidcExchangeRequest(new URLSearchParams('code=abc%20123&state=s-1&iss=idp'));

    expect(request).toEqual({ code: 'abc 123', params: 'code=abc+123&state=s-1&iss=idp' });
  });

  it('rejects a callback without a code', () => {
    expect(() => buildOidcExchangeRequest(new URLSearchParams('state=s-1'))).toThrow(InvalidSsoCallbackError);
  });
});
