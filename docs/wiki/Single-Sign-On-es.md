# Inicio de sesión federado: entrar con un proveedor de identidad

[English](Single-Sign-On.md) | [Português (Brasil)](Single-Sign-On-pt-BR.md) | Español

**Proveedores OIDC privados.** Por defecto, el panel se conecta directamente a direcciones HTTPS públicas. Para un proveedor interno, defina `OIDC_PRIVATE_ORIGINS` en el entorno del servicio con los orígenes exactos separados por comas (por ejemplo, `https://idp.interno:8443`). Incluya el protocolo y el puerto explícito, sin la ruta. Reinicie el servicio antes de la prueba. HTTP solo se permite en orígenes de bucle local indicados expresamente.

El panel siempre ha tenido dos puertas, y el inicio de sesión federado añade una tercera forma de
*crear una sesión*, no un tercer tipo de sesión. La cookie que se entrega al final del flujo federado
es byte a byte la que entrega hoy el formulario local, firmada con el mismo secreto por proceso en
[`src/nine_rtksync/session.py`](https://github.com/pathbit/9RTKSync/blob/main/src/nine_rtksync/session.py).

> **Es opcional y empieza apagado.** Sin nada configurado, el panel se comporta exactamente como hoy:
> la pantalla de inicio de sesión es la misma, y las rutas `/sso/` responden 404 como cualquier ruta
> que no existe.

---

## Qué está implementado y qué no

| | Estado |
|---|---|
| Inicio OIDC (descubrimiento, PKCE, intercambio de código, userinfo, lista de autorizados) | **Implementado**, sin dependencias externas |
| Pestaña de configuración SAML2 | Disponible con la compilación SAML opcional |
| Inicio SAML2 (validación de aserciones) | Valida respuestas firmadas con la dependencia opcional `python3-saml` |
| Cierre de sesión federado (single logout) | **Fuera de alcance** |

La dependencia opcional se encarga de la canonicalización XML y de la verificación de firmas.

---

## La regla, de punta a punta

1. La pantalla de inicio de sesión mantiene el formulario local de usuario y contraseña salvo que se
   desactive **Inicio local**. Manténgalo activado, para que un proveedor de identidad caído no le
   deje fuera del navegador.
2. Cuando el inicio de sesión federado está configurado **y** el documento de descubrimiento del
   proveedor responde, la pantalla dibuja además un **enlace** (nunca un formulario: la política de
   contenido del propio panel declara `form-action 'self'`, y el navegador bloquea sin error visible
   un formulario que apunte fuera).
3. El navegador envía al proveedor el desafío PKCE, el `state` y el `nonce`. El panel
   guarda el verificador, el `state` y el `nonce` en memoria durante un máximo de diez minutos.
   La cookie de `/sso/` solo contiene un identificador aleatorio firmado de un solo uso.
4. A la vuelta, antes de crear ninguna sesión, el panel comprueba, deteniéndose en el primer fallo:
   la firma de la cookie de estado; `state`; la presencia del código de autorización; el intercambio
   del código en el proveedor; después `iss`, `aud`, `azp`, `exp`, `iat` y `nonce` del token de
   identidad; después el sujeto leído del endpoint de información del usuario contra el del token;
   después `email_verified`; después la lista de autorizados.
5. Solo entonces se emite la cookie de sesión, para el principal `sso:<e-mail>`. Al guardar las
   credenciales del panel se rechaza un nombre de usuario local con esa forma.
   La lista de autorizados se vuelve a leer en cada petición: quitar a una persona de ella, o apagar
   el inicio de sesión federado, termina de inmediato la sesión abierta de esa persona.
6. Todos los fallos muestran **un** mismo mensaje. Distinguir «state incorrecto» de «correo no
   autorizado» le dice a un atacante hasta dónde llegó; el detalle va al log interno, que nunca lleva
   el código ni ningún token.

---

## Configurarlo con Google (ejemplo completo)

**Antes que nada**: el inicio de sesión federado necesita una **dirección pública fija**. Un túnel
rápido obtiene una dirección nueva en cada arranque, y la dirección de retorno que registró en el
proveedor deja de coincidir en cuanto cambia: cada inicio de sesión falla entonces con un error del
lado del proveedor que no puede arreglar desde aquí. Use un túnel con nombre o Tailscale. Vea
[Acceso remoto](Remote-Access-es.md).

1. **En la consola de Google Cloud**, cree un cliente OAuth de tipo *Web application*.
2. Añada el **URI de redirección autorizado**. El panel muestra la cadena exacta que hay que copiar,
   en el botón **Configuración**, una vez que rellena la dirección pública; es su dirección pública
   seguida de `/sso/oidc/callback`. Un carácter de diferencia y Google rechaza el intercambio.
3. Copie el ID de cliente y el secreto de cliente.
4. **En el panel**, inicie sesión en local y abra **Configuración** en la barra superior.
5. Rellene, en la pestaña OIDC:
   - *Habilitar OpenID Connect (OIDC)*: activado
   - *Dirección pública del panel*: su dirección fija, solo esquema y host
   - *Emisor (issuer)*: `https://accounts.google.com`
   - *Identificador del cliente* y *Secreto del cliente*
   - *Dominios autorizados*: el dominio de su empresa. **Es obligatorio**. Sin él, «entrar con
     Google» significa que cualquier cuenta de Google del planeta puede entrar en su panel.
6. Escriba su **contraseña actual del panel** y guarde. La contraseña se exige además de la sesión a
   propósito: quien robe una cookie de sesión de ocho horas no debe poder apuntar el panel a un
   proveedor de identidad propio y ponerse en la lista de autorizados.
7. Cierre la sesión y compruebe que la pantalla de inicio de sesión muestra ahora tanto el formulario
   local como el botón del proveedor.

Cualquier proveedor que publique un documento de descubrimiento funciona igual: Microsoft Entra,
Okta, Authentik, Keycloak. Dos notas sobre las comprobaciones anteriores: el emisor debe coincidir con
el campo `issuer` del documento de descubrimiento carácter por carácter, y los proveedores que omiten
`email_verified` no pasan, porque un panel que lee credenciales vivas no debe fiarse de una dirección
de correo sin confirmar.

### Dónde vive el secreto

El secreto de cliente **nunca** entra en la base de datos de preferencias, y cargar la página nunca lo
devuelve al navegador: la pantalla solo dice que hay un valor guardado y ofrece un campo para
reemplazarlo. Guardar con ese campo vacío conserva el valor actual.

Dos sitios, por orden de prioridad:

1. `OIDC_CLIENT_SECRET` en el entorno. Cuando está definida, el entorno es la fuente de verdad y la
   pantalla bloquea el campo, la misma regla que ya sigue `DASHBOARD_PASSWORD`.
2. Un archivo llamado `.sso_client_secret`, creado con modo `0600` junto a la credencial de
   recuperación, dentro del directorio de datos (`DATA_DIR`, o el directorio de la base de datos del
   gateway).

Si no existe ninguno, el inicio de sesión federado no se activa. No se activa a la callada sin un
secreto, lo que pondría en la pantalla de inicio de sesión un botón que lleva a un fallo genérico.

---

## Cuando el proveedor se cae

Nada de esto le deja atrapado fuera del panel. De menos a más drástico:

1. **El formulario local sigue mientras Inicio local esté activado**, con su usuario y contraseña del
   panel.
2. **La credencial de recuperación sigue funcionando.** Vea [Autenticación](Authentication-es.md).
3. **La puerta no HTML sigue abierta.** `curl`, cron y la monitorización entran con Basic Auth, que
   nunca pasa por el inicio de sesión federado. Con **Inicio local** desactivado acepta solo la
   credencial de recuperación.
4. **El botón desaparece solo.** La pantalla de inicio de sesión pide al proveedor su documento de
   descubrimiento; si eso falla, el botón simplemente no se dibuja, y el fallo se recuerda durante un
   minuto para que un proveedor muerto no haga esperar un tiempo de espera a cada pantalla de inicio
   de sesión.
5. **El interruptor de emergencia**: defina `SSO_DISABLED=1` en el entorno y vuelva a levantar el
   contenedor. Prevalece sobre la base de datos sin tocarla, así que no se pierde nada de lo que
   configuró cuando retira la variable.
6. **Desde la pantalla**: abra Configuración, desactive **Habilitar OpenID Connect (OIDC)**, escriba la
   contraseña del panel y guarde.

Una cosa que parece un error y no lo es: cerrar sesión termina solo la sesión del **panel**. Su sesión
en el proveedor de identidad sigue abierta, así que pulsar de nuevo el botón del proveedor vuelve a
entrar sin pedir contraseña. El cierre de sesión federado no está implementado.

---

## Las rutas

| Ruta | Quién la llama | Sesión requerida |
|---|---|---|
| `/sso/oidc/start` | el navegador, desde la pantalla de inicio de sesión | no: es la sesión que existe para crear |
| `/sso/oidc/callback` | el navegador, al volver del proveedor | no: mismo motivo |
| `/sso/saml/start` | el navegador, desde la pantalla de inicio de sesión | no: mismo motivo |
| `/sso/saml/acs` | el navegador, enviando la aserción del proveedor | no: mismo motivo |
| `/sso/saml/metadata` | el operador, para entregar la descripción del servicio al proveedor | sí |
| `/actions/sso` | la pantalla de configuración | sí, **más la contraseña actual del panel** |

Las cuatro públicas comparten un tope de intentos por dirección propio, del tamaño del que tiene el
formulario de inicio de sesión, responden 404 mientras el inicio de sesión federado no esté
configurado y activado, y están declaradas con su motivo en `tests/test_nothing_without_login.py`, que
es la guarda que rechaza cualquier ruta nueva que escape al requisito de sesión. Una página de otro
sitio que incruste una de las cuatro públicas recibe **403** y no se cuenta nada.

Dos detalles que son decisiones, no casualidades:

- La dirección de retorno enviada al proveedor se construye siempre a partir de la dirección pública
  configurada, **nunca** a partir de la cabecera `Host` de la petición. `Host` lo elige quien llama, y
  derivar de él la dirección de retorno es la definición de una redirección abierta.
- El callback responde **200 con una pequeña página que se refresca hacia `/`**, no un 302. Una
  cadena de redirecciones iniciada en otro sitio no lleva una cookie `SameSite=Strict` en el siguiente
  salto, así que un 302 dejaría al operador en la pantalla de inicio de sesión con una sesión
  perfectamente válida. Ningún parámetro del retorno se usa nunca como destino; siempre es `/`.

---

## SAML 2.0

El panel usa el extra `saml` de Python. Construya el contenedor con el extra desde la raíz del
repositorio.

```bash
docker build --build-arg ENABLE_SAML=1 -t 9rtksync:saml .
```

Defina `image: 9rtksync:saml` para el servicio de sincronización en Compose. La imagen estándar
ofrece OIDC.

El [ejemplo de Keycloak con Docker](https://github.com/pathbit/9RTKSync/tree/main/examples/saml-keycloak) registra los tres paneles de prueba. En ese ejemplo, el descriptor del realm está en `http://localhost:19557/realms/rtksync-lab/protocol/saml/descriptor`.

En Keycloak, cree un cliente SAML con el entity ID del panel en `/sso/saml/metadata` y el endpoint POST en `/sso/saml/acs`. Active las firmas tanto de la respuesta como de la aserción, use un NameID con formato de correo y deje la aserción sin cifrar. Desactive **Client signature required** en este cliente. El panel envía su AuthnRequest por HTTP-Redirect. Copie del descriptor del realm el entity ID del IdP, la URL de SSO HTTP-Redirect y el certificado de firma. Introdúzcalos en el panel junto con su URL base y la lista de correos o dominios autorizados. Los operadores autenticados pueden descargar los metadatos del SP.
