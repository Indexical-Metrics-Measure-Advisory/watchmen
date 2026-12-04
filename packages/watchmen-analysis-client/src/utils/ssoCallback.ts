// Turns what the identity provider appended to the callback url into the body expected
// by the Watchmen token exchange endpoints (`POST /token/exchange-saml`, `POST /token/exchange-oidc`).

export type SsoProvider = 'saml2' | 'oidc';

/** Body of `POST /token/exchange-saml`. Only the response itself is mandatory, the rest may be absent. */
export interface Saml2ExchangeRequest {
  data: string;
  relayState: string | null;
  algorithm: string | null;
  signature: string | null;
}

/** Body of `POST /token/exchange-oidc`. `params` carries the whole query string, as the backend accepts either form. */
export interface OidcExchangeRequest {
  code: string;
  params: string;
}

/** The callback url does not carry what the provider was expected to send back. */
export class InvalidSsoCallbackError extends Error {
  constructor(missing: string) {
    super(`The sign-in response is missing the ${missing} parameter.`);
    this.name = 'InvalidSsoCallbackError';
  }
}

const requireParam = (params: URLSearchParams, name: string): string => {
  const value = params.get(name);
  if (!value) {
    throw new InvalidSsoCallbackError(name);
  }
  return value;
};

export const buildSaml2ExchangeRequest = (params: URLSearchParams): Saml2ExchangeRequest => ({
  data: requireParam(params, 'SAMLResponse'),
  relayState: params.get('RelayState'),
  algorithm: params.get('SigAlg'),
  signature: params.get('Signature'),
});

export const buildOidcExchangeRequest = (params: URLSearchParams): OidcExchangeRequest => ({
  code: requireParam(params, 'code'),
  params: params.toString(),
});
