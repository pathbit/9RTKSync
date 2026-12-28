# Lab Keycloak for the three RTKSync dashboards

English | [Português (Brasil)](README.pt-BR.md) | [Español](README.es.md)

The compose file starts a SAML realm at `http://localhost:19557` and registers the test dashboards of
9RTKSync, OmniRTKSync and LiteLlmRTKSync. The identity provider's port is bound to loopback.

## Start the identity provider

At the root of 9RTKSync, set a throwaway password for the lab accounts and start Keycloak:

```sh
export SAML_EXAMPLE_PASSWORD="$(openssl rand -hex 18)"
docker compose -f examples/saml-keycloak/compose.yml up -d
```

In each synchronizer's repository, set the variables its test compose requires and start the
dashboard with the SAML extra:

```sh
ENABLE_SAML=1 docker compose -f docker-compose.test.yml up -d --build
```

## Configure the dashboard

Open the dashboard and sign in with the test administrator or the recovery credential.

| Synchronizer | Base URL |
| --- | --- |
| 9RTKSync | `http://127.0.0.1:19091` |
| OmniRTKSync | `http://127.0.0.1:19092` |
| LiteLlmRTKSync | `http://127.0.0.1:9093` |

In the single sign-on settings:

1. Enable SAML, enter the base URL and allow the e-mail `operator@example.test`.
2. Use `http://localhost:19557/realms/rtksync-lab` as the IdP entity ID and
   `http://localhost:19557/realms/rtksync-lab/protocol/saml` as the SSO URL.
3. Copy the X.509 signing certificate from the
   [realm descriptor](http://localhost:19557/realms/rtksync-lab/protocol/saml/descriptor).
4. Check the configuration and save it with the current dashboard password.

Open a private browser window and sign in with SAML. The `operator` account opens the dashboard. The
`visitor` account signs in at Keycloak and is refused by the dashboard with a generic message. Both
use the password set above.

## Stop it

```sh
docker compose -f examples/saml-keycloak/compose.yml down
unset SAML_EXAMPLE_PASSWORD
```
