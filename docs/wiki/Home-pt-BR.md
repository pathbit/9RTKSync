# 9RTKSync

[English](Home.md) | Português (Brasil) | [Español](Home-es.md)

**9Router Universal Token & Connection Synchronizer** — um guardião de alta disponibilidade para
gateways [9Router](https://github.com/decolua/9router). Mantém vivas as contas OAuth, conserta
formatos de credencial que o gateway não consegue ler, remove travas de rate limit antigas e
informa exatamente por que cada conexão foi ou não renovada.

A fonte destes guias é a pasta [`docs/wiki/`](https://github.com/pathbit/9RTKSync/tree/main/docs/wiki) do repositório principal. Abra um pull request lá para atualizá-los. O GitHub Actions os republica quando as mudanças chegam ao `main`, depois que a Wiki tiver sido inicializada.

---

## Páginas

| Página | O que cobre |
| :--- | :--- |
| [Instalação](Installation-pt-BR.md) | Docker Compose e ambiente virtual local |
| [Implantação com Docker](Docker-Deployment-pt-BR.md) | Docker run, Compose, Headroom, Tunnel, Tailscale |
| [Configuração](Configuration-pt-BR.md) | Todas as variáveis de ambiente |
| [Variantes de gateway](Gateway-Variants-pt-BR.md) | Forks e reescritas do 9Router: quais funcionam e o que definir em cada um |
| [Painel](Dashboard-pt-BR.md) | O painel renderizado no servidor, o seletor de idioma, os logs do cron |
| [Autenticação](Authentication-pt-BR.md) | Credenciais, modo headless, recuperação de emergência |
| [Entrada federada (SSO)](Single-Sign-On-pt-BR.md) | Entrada OIDC opcional ao lado do formulário local, e como voltar quando o provedor cai |
| [Logs](Logging-pt-BR.md) | Log persistente em arquivo, rotação, retenção de 30 dias |
| [Arquitetura](Architecture-pt-BR.md) | Como o motor de sincronização fala com o banco do 9Router |
| [Acesso remoto](Remote-Access-pt-BR.md) | Tunnel, Tailscale e o que precisa estar ligado antes de qualquer um dos dois |
| [Teste de saída de rede](Egress-Testing-pt-BR.md) | Uma bancada que prova de onde o tráfego realmente sai |
| [Saída de rede e várias sessões](Egress-And-Multi-Session-pt-BR.md) | Por que várias contas dividindo um endereço de saída são o risco, e o que o gateway modela |
| [Licenciamento e capacidade](Licensing-And-Capacity-pt-BR.md) | Quantas assinaturas para quantas pessoas, e qual campo responde isso |
| [Solução de problemas](Troubleshooting-pt-BR.md) | Sintomas concretos e o que eles de fato significam |
| [Correções no upstream](Upstream-Fixes-pt-BR.md) | Bugs achados nos gateways e os patches enviados a eles |

---

## O projeto irmão

Se você roda o [OmniRoute](https://github.com/cheaper-inference/OmniRoute) em vez do 9Router, use o
[OmniRTKSync](https://github.com/pathbit/OmniRTKSync), que trabalha com o esquema relacional
daquele gateway. Os dois projetos têm o mesmo contrato de painel, log, autenticação e configuração;
só mudam a camada de banco e o conjunto de provedores. Para um proxy
[LiteLLM](https://github.com/BerriAI/litellm) há um terceiro irmão, o
[LiteLlmRTKSync](https://github.com/pathbit/LiteLlmRTKSync): ele compartilha o código de
autenticação, sessão e log, mas lê a API administrativa do proxy e nunca escreve no gateway.

Os três sincronizadores escutam na **porta 9090 dentro do contêiner**. As portas publicadas no host
são diferentes para que possam rodar lado a lado: `9091` para o 9RTKSync, `9092` para o
OmniRTKSync, `9093` para o LiteLlmRTKSync.

---

## Licença

MIT — veja [LICENSE](https://github.com/pathbit/9RTKSync/blob/main/LICENSE).

Feito pela [Pathbit](https://www.pathbit.com.br/).
