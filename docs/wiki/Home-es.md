# 9RTKSync

[English](Home.md) | [Português (Brasil)](Home-pt-BR.md) | Español

**9Router Universal Token & Connection Synchronizer**: un guardián de alta disponibilidad para
gateways [9Router](https://github.com/decolua/9router). Mantiene vivas las cuentas OAuth, repara los
formatos de credenciales que el gateway no puede leer, limpia los bloqueos por límite de tasa
vencidos e informa exactamente por qué cada conexión se renovó o no.

La fuente de estas guías es [`docs/wiki/`](https://github.com/pathbit/9RTKSync/tree/main/docs/wiki) en el repositorio principal. Para actualizarlas, abra allí un pull request. GitHub Actions las republica cuando los cambios llegan a `main` una vez inicializada la Wiki.

---

## Páginas

| Página | Qué cubre |
| :--- | :--- |
| [Instalación](Installation-es.md) | Docker Compose y entorno virtual local |
| [Despliegue con Docker](Docker-Deployment-es.md) | Docker run, Compose, Headroom, túnel, Tailscale |
| [Configuración](Configuration-es.md) | Todas las variables de entorno |
| [Variantes del gateway](Gateway-Variants-es.md) | Forks y reescrituras de 9Router: cuáles funcionan y qué configurar en cada uno |
| [Panel](Dashboard-es.md) | El panel generado en el servidor, el selector de idioma, los logs del cron |
| [Autenticación](Authentication-es.md) | Credenciales, modo headless, recuperación de emergencia |
| [Inicio de sesión federado](Single-Sign-On-es.md) | Inicio OIDC opcional junto al formulario local, y cómo volver a entrar cuando el proveedor está caído |
| [Logs](Logging-es.md) | Log persistente en archivo, rotación, retención de 30 días |
| [Arquitectura](Architecture-es.md) | Cómo habla el motor de sincronización con la base de datos de 9Router |
| [Acceso remoto](Remote-Access-es.md) | Túnel, Tailscale y lo que debe estar activado antes de cualquiera de los dos |
| [Pruebas de salida de red](Egress-Testing-es.md) | Un banco que demuestra desde dónde sale realmente el tráfico |
| [Salida de red y multisesión](Egress-And-Multi-Session-es.md) | Por qué el riesgo está en varias cuentas compartiendo una dirección de salida, y qué modela el gateway |
| [Licencias y capacidad](Licensing-And-Capacity-es.md) | Cuántas suscripciones para cuántos desarrolladores, y qué campo lo responde |
| [Solución de problemas](Troubleshooting-es.md) | Síntomas concretos y qué significan en realidad |
| [Correcciones upstream](Upstream-Fixes-es.md) | Errores encontrados en los gateways y los parches enviados upstream |

---

## El proyecto hermano

Si usa [OmniRoute](https://github.com/cheaper-inference/OmniRoute) en lugar de 9Router, use
[OmniRTKSync](https://github.com/pathbit/OmniRTKSync), que apunta al esquema relacional de ese
gateway. Los dos proyectos comparten el mismo contrato de panel, logs, autenticación y
configuración; solo difieren la capa de base de datos y el conjunto de proveedores. Para un proxy
[LiteLLM](https://github.com/BerriAI/litellm) hay un tercer hermano,
[LiteLlmRTKSync](https://github.com/pathbit/LiteLlmRTKSync): comparte el código de autenticación,
sesión y logs, pero lee la API administrativa del proxy y nunca escribe en el gateway.

Los tres sincronizadores escuchan en el **puerto 9090 dentro de su contenedor**. Los puertos
publicados en el host difieren para que puedan convivir: `9091` para 9RTKSync, `9092` para
OmniRTKSync, `9093` para LiteLlmRTKSync.

---

## Licencia

MIT; vea [LICENSE](https://github.com/pathbit/9RTKSync/blob/main/LICENSE).

Creado por [Pathbit](https://www.pathbit.com.br/).
