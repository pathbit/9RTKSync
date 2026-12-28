# Keycloak de laboratório para os três painéis RTKSync

[English](README.md) | Português (Brasil) | [Español](README.es.md)

O arquivo do compose inicia um realm SAML em `http://localhost:19557` e registra os painéis de
teste do 9RTKSync, do OmniRTKSync e do LiteLlmRTKSync. A porta do provedor de identidade fica presa
ao loopback.

## Subir o provedor de identidade

Na raiz do 9RTKSync, defina uma senha descartável para as contas do laboratório e suba o Keycloak:

```sh
export SAML_EXAMPLE_PASSWORD="$(openssl rand -hex 18)"
docker compose -f examples/saml-keycloak/compose.yml up -d
```

No repositório de cada sincronizador, defina as variáveis que o compose de teste dele exige e suba o
painel com o extra SAML:

```sh
ENABLE_SAML=1 docker compose -f docker-compose.test.yml up -d --build
```

## Configurar o painel

Abra o painel e entre com o administrador de teste ou com a credencial de recuperação.

| Sincronizador | URL base |
| --- | --- |
| 9RTKSync | `http://127.0.0.1:19091` |
| OmniRTKSync | `http://127.0.0.1:19092` |
| LiteLlmRTKSync | `http://127.0.0.1:9093` |

Na configuração de entrada federada:

1. Habilite SAML, informe a URL base e autorize o e-mail `operator@example.test`.
2. Use `http://localhost:19557/realms/rtksync-lab` como Entity ID do IdP e
   `http://localhost:19557/realms/rtksync-lab/protocol/saml` como URL de SSO.
3. Copie o certificado X.509 de assinatura do
   [descritor do realm](http://localhost:19557/realms/rtksync-lab/protocol/saml/descriptor).
4. Confira a configuração e salve com a senha atual do painel.

Abra uma janela privada do navegador e entre pelo SAML. A conta `operator` abre o painel. A conta
`visitor` autentica no Keycloak e é recusada pelo painel com uma mensagem genérica. As duas usam a
senha definida acima.

## Parar

```sh
docker compose -f examples/saml-keycloak/compose.yml down
unset SAML_EXAMPLE_PASSWORD
```
