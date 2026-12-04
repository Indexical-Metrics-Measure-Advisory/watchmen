# Watchmen Analysis Client

## Single sign-on (SAML2 / OIDC)

The login page asks the Watchmen backend which login method to use (`GET /auth/config`). When the answer is `saml2` or `oidc`, the browser is sent straight to the identity provider and comes back to a callback route of this client, which exchanges the response for a token and returns the user to the page he came from.

| Method | Callback route | Address to configure |
| --- | --- | --- |
| SAML2 | `/saml/callback` | `https://<host><web context>/saml/callback` |
| OIDC | `/oidc/callback` | `https://<host><web context>/oidc/callback` |

`<web context>` is the path this client is served under (`VITE_WEB_CONTEXT`, for example `/analysis`).

Point the backend at these addresses and register them with the identity provider:

- SAML2: `SAML_SP_ASSERT_URL`. Only the HTTP-Redirect binding is supported for the SAML response.
- OIDC: the `redirect_uri` inside `OIDC_LOGIN_PARAMS`.

The backend keeps a single callback configuration, so within one environment only one client (this one or the web client) can be the landing page of a single sign-on.
