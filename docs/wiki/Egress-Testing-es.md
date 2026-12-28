# Probar desde dónde sale realmente el tráfico

[English](Egress-Testing.md) | [Português (Brasil)](Egress-Testing-pt-BR.md) | Español

Vincular una cuenta a un proxy es fácil de configurar y difícil de verificar. El panel muestra la
vinculación, la prueba del pool dice OK, y nada de eso responde a la pregunta que importa: **cuando
el proxy se cae, ¿el gateway se detiene, o sale en silencio en directo, por la dirección de la propia
máquina, llevando el token de la cuenta?**

La diferencia entre esas dos respuestas es la diferencia entre aislamiento y apariencia de
aislamiento. Esta página es un banco de pruebas que la responde empíricamente.

---

## El banco de pruebas

```bash
docker compose -f docker-compose.egress-test.yml up -d
tools/check_egress.sh
docker compose -f docker-compose.egress-test.yml down -v
```

Tres contenedores, ninguno de los cuales toca internet:

| Contenedor | Dirección | Función |
| :--- | :--- | :--- |
| `9rtk-proxy-a` | `172.31.0.11` | un proxy HTTP |
| `9rtk-proxy-b` | `172.31.0.12` | un segundo, para distinguir «pasó por *un* proxy» de «pasó por *este* proxy» |
| `9rtk-echo` | `172.31.0.20` | el árbitro: responde con la dirección de origen que vio |

El árbitro es lo que hace esto verificable. Devuelve JSON:

```json
{"seen_from": "172.31.0.11", "via": "1.1 squid/6.13", "forwarded_for": "172.31.0.2"}
```

`seen_from` es lo esencial: sin adivinar, sin servicios de IP de terceros, sin depender de la suerte
de la red.

## Qué comprueba el script

1. **Línea base**: sin proxy, el árbitro ve la dirección de la máquina.
2. **A través de un proxy**: el árbitro ve la dirección del *proxy*.
3. **Dos proxies, dos direcciones**: lo que hace posible una dirección por cuenta.
4. **Proxy caído**: la petición debe **fallar**. Si aun así tiene éxito, salió en directo, y esa es
   la fuga silenciosa.
5. **Proxy de vuelta**: la salida regresa con él.

El paso 4 es el único que separa el aislamiento de su apariencia.

## Apuntarlo a un gateway real

El script tal como se distribuye usa `curl`, que verifica el propio banco. Para medir la decisión del
**gateway**, configure el proxy en el gateway y deje que él haga la petición:

```bash
# 1. ponga el gateway en la red del banco
docker network connect 9rtk-egress-net <gateway-container>

# 2. registre el pool con la API del propio gateway, con una sesión de su
#    panel: sin ella, 9Router 0.6.5 responde 401 a la segunda petición
curl -s -c gateway.cookies -X POST http://127.0.0.1:8081/api/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"password":"<the gateway password>"}'
curl -s -b gateway.cookies -X POST http://127.0.0.1:8081/api/proxy-pools \
  -H 'Content-Type: application/json' \
  -d '{"name":"bench","proxyUrl":"http://172.31.0.11:3128","isActive":true,"strictProxy":true}'

# 3. vincúlelo a una conexión y observe el log del proxy mientras fluye tráfico
docker logs -f 9rtk-proxy-a
```

Una línea como `172.31.0.2 TCP_TUNNEL/200 CONNECT api.provider.com:443` es la dirección del
contenedor del gateway pasando por el proxy: la vinculación funciona.

Después detenga el proxy y vuelva a enviar tráfico. **Si la petición sigue teniendo éxito, el gateway
recurrió a la conexión directa.**

## Qué se midió aquí

Contra 9Router 0.6.5 (medido el 2026-12-25). No se usó el banco de esta página: el gateway, un proxy
de reenvío y un proveedor falso como árbitro se ejecutaron en redes Docker sin salida al exterior,
una vez en un rango privado (`10.78.34.0/24`) y otra en uno no privado (`203.0.113.0/24`), con los
mismos resultados en ambos. Las dos peticiones del paso 2 las envió un script, no `curl`.

- registrar el pool: el `/api/proxy-pools` del gateway respondió `401` sin sesión y `201` con ella,
  para el cuerpo mostrado arriba;
- la vinculación del pool funciona: con el proxy en marcha, el árbitro vio la dirección del proxy y
  el proxy registró un `CONNECT` procedente del contenedor del gateway;
- **`strictProxy` true, proxy detenido**: el chat respondió `503`,
  `Proxy required but failed (strictProxy=true)`, tras 21 a 51 segundos, en las cuatro rondas, y el
  árbitro no vio ninguna petición;
- **`strictProxy` false, proxy detenido**: el chat respondió `200` tras 3 a 11 segundos, en las
  cuatro rondas, y el árbitro vio la dirección del propio gateway. Nada en la respuesta dice que
  salió en directo; el único rastro es una línea en el log del gateway
  (`[ProxyFetch] Proxy failed, falling back to direct`);
- la **vía de prueba del pool** detecta un proxy muerto: `"ok":false`,
  `"error":"Proxy test timed out"`. Pide al proxy `google.com:443`, no su proveedor, así que en un
  banco sin salida falla también con el proxy en marcha. Una prueba fallida dejó el pool con
  `isActive: false`. Desde entonces, incluso con el proxy otra vez en marcha, una conexión vinculada
  al pool estricto respondió `503`, `Proxy required but none resolved (strictProxy=true)`, y una
  vinculada al pool no estricto se sirvió en directo.

Así que: **pruebe la vía por la que pasa su tráfico, no la que le ofrece el panel.** No hacen la
misma pregunta.
