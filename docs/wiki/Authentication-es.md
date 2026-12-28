# Autenticación

[English](Authentication.md) | [Português (Brasil)](Authentication-pt-BR.md) | Español

Los navegadores inician sesión en `/login` y reciben una cookie de sesión válida durante 8 horas, o
hasta que se cierra la sesión, lo que la termina en el servidor; un cliente que no pide HTML (curl,
monitorización) usa HTTP Basic Auth con las mismas credenciales. Se evalúan tres fuentes de
credenciales en un orden fijo, implementadas en [`src/nine_rtksync/auth.py`](https://github.com/pathbit/9RTKSync/blob/main/src/nine_rtksync/auth.py)
y cubiertas por `tests/test_auth_recovery.py`.

---

## La regla

Un intento de inicio de sesión se acepta cuando se cumple **cualquiera** de estas condiciones:

1. **Coinciden las credenciales guardadas.** Una vez definida la contraseña desde la pantalla, esas
   credenciales guardadas son la única entrada normal.
2. **Coinciden las credenciales del entorno.** Con `DASHBOARD_PASSWORD` definida, el entorno
   sustituye a las credenciales guardadas (vea [Modo headless](#modo-headless)). Sin ninguna de las
   dos, solo la credencial de recuperación abre el panel.
3. **El usuario es `admin` y la contraseña es igual a la credencial de recuperación.** Es la vía de
   emergencia, haya lo que haya guardado.

Con **Inicio local** desactivado ([Inicio de sesión federado](Single-Sign-On-es.md)) solo se
comprueba la tercera, y solo por HTTP Basic. Cualquier otra cosa no es válida. Todas las
comparaciones usan `hmac.compare_digest`, así que una contraseña errónea no filtra información por
los tiempos de respuesta.

```
                   ┌──────────────────────────┐
 admin + hash ────►│  siempre aceptado        │
                   └──────────────────────────┘
                   ┌──────────────────────────┐
 hay guardadas ───►│  solo las guardadas      │
                   └──────────────────────────┘
                   ┌──────────────────────────┐
 nada guardado ───►│  la de recuperación      │
                   └──────────────────────────┘
```

---

## Primer inicio de sesión

**No hay contraseña de fábrica.** Un valor fijo por defecto es una credencial pública: viene en el
README, se copia en cada despliegue y es lo primero que cualquiera prueba. Por eso el panel no tiene
ninguna.

En el primer arranque, una vez que el gateway creó la carpeta de su base de datos, se escribe una
credencial de recuperación aleatoria en `<DB_PATH dir>/.dashboard_recovery` con modo `0600`, y
**nunca se imprime en el log**: el stdout del contenedor suele recogerse, reenviarse y leerlo mucha
gente. Léala una vez:

```bash
docker exec <container> cat /app/data/db/.dashboard_recovery
```

Entre con el usuario `admin` y ese valor y después defina su propia contraseña en la pantalla. Hasta
que lo haga, el panel muestra un aviso de seguridad.

Cambiar la contraseña pide la actual. Una sesión abierta con la credencial de recuperación pide solo
la nueva: es la forma de volver tras olvidarla.
Desde una sesión de navegador, `POST /api/change-password` la recibe como `currentPassword`.
Una contraseña nueva tiene de 8 a 20 caracteres, con una mayúscula, una minúscula, un dígito y un
carácter especial.

Para saltarse todo esto, defina `DASHBOARD_USER` y `DASHBOARD_PASSWORD` en el entorno (vea
[Modo headless](#modo-headless)), o fije su propio valor de recuperación con
`DASHBOARD_RECOVERY_HASH`.

---

## Modo headless

Definir `DASHBOARD_PASSWORD` en el entorno convierte al entorno en la **fuente de verdad**
(`DASHBOARD_USER` por sí sola no):

- Las credenciales guardadas desde la pantalla se ignoran.
- Cambiar la contraseña desde el panel responde `409 Conflict`, con un mensaje que dice de dónde
  vienen las credenciales.

Sin esto, un solo cambio de contraseña desde la pantalla dejaría las dos variables inertes para
siempre: el archivo ganaría siempre y un contenedor redesplegado conservaría la contraseña antigua.

Para devolver el control al panel, quite las dos variables y reinicie.

---

## Recuperación de emergencia

Si se pierde la contraseña de la pantalla, entre con el usuario **`admin`** y la **credencial de
recuperación** como contraseña.

**De dónde sale el hash**

1. `DASHBOARD_RECOVERY_HASH`, si está definida. Fije aquí su propio valor para despliegues
   reproducibles; el compose de ejemplo la pasa desde `.env`.
2. En caso contrario, un valor aleatorio generado en el primer arranque, escrito en
   `.dashboard_recovery` junto a los demás archivos de estado del panel, con modo `0600`. El valor
   nunca se registra; el log de arranque dice una vez, en `WARNING`, dónde leerlo:

```
[AUTH] Recovery credential generated for user 'admin'. Read it with: docker exec <container> cat /app/data/db/.dashboard_recovery  (or pin your own with DASHBOARD_RECOVERY_HASH)
```

**Recuperarlo más tarde**

```bash
docker exec 9rtk-sync cat /app/data/db/.dashboard_recovery
```

**Notas**

- La vía de recuperación solo acepta el usuario `admin`. El hash por sí solo, con cualquier otro
  usuario, se rechaza.
- Una credencial de recuperación vacía nunca da acceso: una contraseña en blanco no puede
  convertirse en llave maestra.
- Si no se puede escribir en el directorio, el hash se genera en memoria y dura solo esa ejecución
  del proceso; el servicio arranca igualmente.

---

## Endurecimiento

El panel y la base de datos SQLite que lee nunca deben ser accesibles desde internet.

- Publique el puerto solo en loopback: `"127.0.0.1:9091:9090"`. El compose de ejemplo ya lo hace.
- La página se sirve con `Cache-Control: no-store`, `X-Frame-Options: DENY`,
  `X-Content-Type-Options: nosniff` y `Referrer-Policy: same-origin`.
- `/api/status` no envía la cabecera `Access-Control-Allow-Origin`, así que otro sitio no puede
  leerlo desde un navegador.
- La página generada nunca contiene access tokens, refresh tokens ni claves de API: solo proveedor,
  nombre, tipo, salud y validez restante.
- Si necesita acceso remoto, póngalo detrás de una VPN o de un proxy inverso con autenticación. No
  exponga el puerto 9091 directamente.
