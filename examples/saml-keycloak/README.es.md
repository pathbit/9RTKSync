# Keycloak de laboratorio para los tres paneles RTKSync

[English](README.md) | [Português (Brasil)](README.pt-BR.md) | Español

El archivo compose levanta un realm SAML en `http://localhost:19557` y registra los paneles de prueba
de 9RTKSync, OmniRTKSync y LiteLlmRTKSync. El puerto del proveedor de identidad está ligado a
loopback.

## Iniciar el proveedor de identidad

En la raíz de 9RTKSync, defina una contraseña desechable para las cuentas de laboratorio e inicie
Keycloak:

```sh
export SAML_EXAMPLE_PASSWORD="$(openssl rand -hex 18)"
docker compose -f examples/saml-keycloak/compose.yml up -d
```

En el repositorio de cada sincronizador, defina las variables que exige su compose de pruebas e
inicie el panel con el extra SAML:

```sh
ENABLE_SAML=1 docker compose -f docker-compose.test.yml up -d --build
```

## Configurar el panel

Abra el panel y entre con el administrador de prueba o con la credencial de recuperación.

| Sincronizador | URL base |
| --- | --- |
| 9RTKSync | `http://127.0.0.1:19091` |
| OmniRTKSync | `http://127.0.0.1:19092` |
| LiteLlmRTKSync | `http://127.0.0.1:9093` |

En la configuración de inicio de sesión federado:

1. Habilite SAML, escriba la URL base y autorice el correo `operator@example.test`.
2. Use `http://localhost:19557/realms/rtksync-lab` como identificador del IdP y
   `http://localhost:19557/realms/rtksync-lab/protocol/saml` como URL de SSO.
3. Copie el certificado X.509 de firma desde el
   [descriptor del realm](http://localhost:19557/realms/rtksync-lab/protocol/saml/descriptor).
4. Revise la configuración y guárdela con la contraseña actual del panel.

Abra una ventana privada del navegador y entre con SAML. La cuenta `operator` abre el panel. La
cuenta `visitor` inicia sesión en Keycloak y el panel la rechaza con un mensaje genérico. Las dos
usan la contraseña definida arriba.

## Detenerlo

```sh
docker compose -f examples/saml-keycloak/compose.yml down
unset SAML_EXAMPLE_PASSWORD
```
