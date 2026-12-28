# Single sign-on: signing in through an identity provider

English | [Português (Brasil)](Single-Sign-On-pt-BR.md) | [Español](Single-Sign-On-es.md)

**Private OIDC providers.** By default, the dashboard connects directly to public HTTPS addresses. For an internal provider, set `OIDC_PRIVATE_ORIGINS` in the service environment to its exact origins, separated by commas (for example, `https://idp.internal:8443`). Include the scheme and any explicit port. Omit the path. Restart the service before testing. HTTP is limited to explicitly listed loopback origins.

The dashboard has always had two doors, and single sign-on adds a third way of
*creating a session* — not a third kind of session. The cookie handed out at the
end of the federated flow is byte for byte the one the local form hands out
today, signed by the same per-process secret in
[`src/nine_rtksync/session.py`](https://github.com/pathbit/9RTKSync/blob/main/src/nine_rtksync/session.py).

> **It is optional, and it starts off.** With nothing configured the dashboard
> behaves exactly as it does today: the sign-in screen is the same, and the
> `/sso/` routes answer 404 like any route that does not exist.

---

## What is implemented, and what is not

| | Status |
|---|---|
| OIDC sign-in (discovery, PKCE, code exchange, userinfo, allowlist) | **Implemented**, no external dependency |
| SAML2 configuration tab | Available with the optional SAML build |
| SAML2 sign-in (assertion validation) | Validates signed responses with the optional `python3-saml` dependency |
| Federated sign-out (single logout) | **Out of scope** |

The optional dependency handles XML canonicalization and signature verification.

---

## The rule, end to end

1. The sign-in screen keeps the local user-and-password form unless **Local
   login** is turned off. Keep it on, so a dead identity provider does not lock
   you out of the browser.
2. When single sign-on is configured **and** the provider's discovery document
   answers, the screen also draws a **link** (never a form: the dashboard's own
   content policy declares `form-action 'self'`, and a form pointing outside is
   blocked by the browser with no visible error).
3. The browser sends the provider a PKCE challenge, `state` and `nonce`. The dashboard
   keeps the verifier, `state` and `nonce` in memory for up to ten minutes. The `/sso/`
   cookie carries only a signed random identifier that the dashboard accepts once.
4. On the return, before any session is created, the dashboard checks, stopping at
   the first failure: the state cookie's signature; `state`; the presence of the
   authorization code; the code exchange at the provider; then `iss`, `aud`,
   `azp`, `exp`, `iat` and `nonce` of the identity token; then the subject read
   from the user-information endpoint against the one in the token; then
   `email_verified`; then the allowlist.
5. Only then is the session cookie issued, for the principal `sso:<e-mail>`. A local user name
   of that form is refused when the dashboard credentials are saved.
   The allowlist is read again on every request: a person removed from it, or single sign-on switched off, ends that person's open session at once.
6. Every failure shows **one** message. Telling apart "wrong state" from "e-mail
   not allowed" tells an attacker how far they got; the detail goes to the
   internal log, which never carries the code or any token.

---

## Configuring it against Google (a worked example)

**Before anything**: single sign-on needs a **fixed public address**. A quick
tunnel gets a new address on every start, and the return address you registered
at the provider stops matching the moment it changes — every sign-in then fails
with a provider-side error you cannot fix from here. Use a named tunnel or
Tailscale. See [Remote Access](Remote-Access.md).

1. **In the Google Cloud console**, create an OAuth client of type *Web
   application*.
2. Add the **authorized redirect URI**. The dashboard shows the exact string to copy
   under the Settings button once you fill in the public address; it is your
   public address followed by `/sso/oidc/callback`. One character of difference
   and Google refuses the exchange.
3. Copy the client ID and the client secret.
4. **In the dashboard**, sign in locally and open **Settings** in the header bar.
5. Fill in, on the OIDC tab:
   - *Enable OpenID Connect (OIDC)*: on
   - *Public dashboard address*: your fixed address, scheme and host only
   - *Issuer*: `https://accounts.google.com`
   - *Client ID* and *Client secret*
   - *Allowed domains*: your company domain — **this is mandatory**. Without it,
     "sign in with Google" means every Google account on the planet can sign in
     to your dashboard.
6. Type your **current dashboard password** and save. The password is required on
   top of the session on purpose: whoever steals an eight-hour session cookie
   must not be able to point the dashboard at an identity provider of their own and
   put themselves on the allowlist.
7. Sign out and check that the sign-in screen now shows both the local form and
   the provider button.

Any provider that publishes a discovery document works the same way — Microsoft
Entra, Okta, Authentik, Keycloak. Two notes from the checks above: the issuer
must match the `issuer` field of the discovery document character for character,
and providers that omit `email_verified` will not pass, because a dashboard that
reads live credentials should not trust an unconfirmed e-mail address.

### Where the secret lives

The client secret **never** goes into the preferences database, and a page load
never sends it back to the browser — the screen says only that a value is
stored, and offers a field to replace it. Saving with that field empty keeps the
current value.

Two places, in order of precedence:

1. `OIDC_CLIENT_SECRET` in the environment. When it is set, the environment is
   the source of truth and the screen locks the field — the same rule
   `DASHBOARD_PASSWORD` already follows.
2. A file named `.sso_client_secret`, created with mode `0600` next to the
   recovery credential, inside the data directory (`DATA_DIR`, or the directory
   of the gateway database).

If neither exists, single sign-on does not turn on. It does not turn on quietly
without a secret, which would put a button on the sign-in screen leading to a
generic failure.

---

## When the provider goes down

Nothing here traps you outside the dashboard. In increasing order of bluntness:

1. **The local form stays while Local login is on**, with your dashboard user and
   password.
2. **The recovery credential still works.** See [Authentication](Authentication.md).
3. **The non-HTML door stays open.** `curl`, cron and monitoring sign in with
   Basic Auth, which never goes through single sign-on. With **Local login** off
   it accepts only the recovery credential.
4. **The button disappears on its own.** The sign-in screen asks the provider
   for its discovery document; when that fails the button is simply not drawn,
   and the failure is remembered for a minute so a dead provider cannot make
   every sign-in screen wait for a timeout.
5. **The emergency switch**: set `SSO_DISABLED=1` in the environment and bring
   the container back up. It beats the database without touching it, so nothing
   you configured is lost when you take the variable back out.
6. **From the screen**: open Settings, switch **Enable OpenID Connect (OIDC)** off, type the
   dashboard password, save.

One thing that looks like a bug and is not: signing out ends the **dashboard**
session only. Your session at the identity provider is still open, so clicking
the provider button again comes back in without asking for a password. Federated
sign-out is not implemented.

---

## The routes

| Route | Who calls it | Session required |
|---|---|---|
| `/sso/oidc/start` | the browser, from the sign-in screen | no — it is the session it exists to create |
| `/sso/oidc/callback` | the browser, coming back from the provider | no — same reason |
| `/sso/saml/start` | the browser, from the sign-in screen | no — same reason |
| `/sso/saml/acs` | the browser, posting the provider's assertion | no — same reason |
| `/sso/saml/metadata` | the operator, to hand the service description to the provider | yes |
| `/actions/sso` | the settings screen | yes, **plus the current dashboard password** |

The four public ones share a per-address attempt cap of their own, the size of
the sign-in form's, answer 404 while single sign-on is not configured and enabled, and
are declared with their reason in `tests/test_nothing_without_login.py`, which is the
guard that refuses any new route escaping the session requirement. A page of another
site that embeds one of the four public ones gets **403** and nothing is counted.

Two details that are decisions, not accidents:

- The return address sent to the provider is always built from the configured
  public address, **never** from the request's `Host` header. `Host` is chosen
  by whoever is calling, and deriving the return address from it is the
  definition of an open redirect.
- The callback answers **200 with a small page that refreshes to `/`**, not a
  302. A redirect chain that started on another site does not carry a
  `SameSite=Strict` cookie on the next hop, so a 302 would land the operator on
  the sign-in screen holding a perfectly valid session. No parameter of the
  return is ever used as the destination; it is always `/`.

---

## SAML 2.0

The dashboard uses the Python `saml` extra. Build the container with the extra from the repository root.

```bash
docker build --build-arg ENABLE_SAML=1 -t 9rtksync:saml .
```

Set `image: 9rtksync:saml` for the sync service in Compose. The standard image offers OIDC.

The [Docker Keycloak example](https://github.com/pathbit/9RTKSync/tree/main/examples/saml-keycloak) registers all three test dashboards. In that example, the realm descriptor is at `http://localhost:19557/realms/rtksync-lab/protocol/saml/descriptor`.

In Keycloak, create a SAML client with the dashboard entity ID at `/sso/saml/metadata` and the POST endpoint at `/sso/saml/acs`. Enable signatures for both the response and assertion, use an email-format NameID and leave the assertion unencrypted. Disable **Client signature required** for this client. The dashboard sends its AuthnRequest over HTTP-Redirect. Copy the IdP entity ID, HTTP-Redirect SSO URL and signing certificate from the realm descriptor. Enter them in the dashboard along with its base URL and the email or domain allowlist. Authenticated operators can download the SP metadata.
