# Várias sessões numa conta: de onde sai o tráfego

[English](Egress-And-Multi-Session.md) | Português (Brasil)

Provedores aceitam mais de uma sessão ativa por conta. O que costuma dar
problema não é a quantidade de sessões, e sim **como elas aparecem de fora**:
quando um gateway distribui várias contas por uma única máquina, todas saem pelo
mesmo endereço, e é esse padrão que chama atenção.

Esta página documenta o que o **9Router** já oferece para controlar isso e o que
o sincronizador mostra a respeito. Cada campo foi lido da imagem
`decolua/9router` em execução e do seu código — `src/lib/network/connectionProxy.js`
e `open-sse/utils/proxyFetch.js`. Não há aqui nenhuma afirmação sobre política de
fornecedor, que não temos como verificar.

## O que o 9Router modela

As saídas ficam na tabela **`proxyPools`** e o vínculo vive **dentro da
conexão**, em `providerSpecificData`:

| Campo | Para que serve |
| --- | --- |
| `proxyPoolId` | Por qual pool a conexão sai. O literal `"__none__"` significa *desativado explicitamente*. |
| `connectionProxyEnabled` | O interruptor legado, por conexão. |
| `connectionProxyUrl` | O endereço legado, usado quando nenhum pool resolve. |
| `connectionNoProxy` | Destinos a alcançar direto, sem passar pelo proxy. |

### Como o endereço é escolhido de fato

O `resolveConnectionProxyConfig()` decide nesta ordem:

1. **`proxyPoolId` definido e pool utilizável** — a linha do pool precisa ter
   `isActive === true` **e** um `proxyUrl` não vazio. Vence a URL do pool.
2. **Senão, cai nos campos legados** da conexão (`connectionProxyEnabled` +
   `connectionProxyUrl`).
3. **Senão, sem proxy nenhum** — a requisição sai pelo endereço do próprio host.

Duas consequências que vale conhecer antes de confiar nisso:

> **Um pool inativo, apagado ou com `proxyUrl` vazio não é usado.** Sem
> `strictProxy` a conexão cai silenciosamente para os campos legados e, se eles
> estiverem vazios, aquela conta volta a dividir o endereço do host. No 9Router
> 0.6.5 a conexão vinculada a um pool inativo com `strictProxy` ligado respondeu
> `503`, `Proxy required but none resolved`. Vincular um pool não basta — ele
> precisa estar utilizável.

> **Pools do tipo `vercel`, `cloudflare` ou `deno` não são proxy HTTP.** São
> relays aplicados por reescrita da URL base, e o resolvedor devolve
> deliberadamente `connectionProxyEnabled: false` para eles, expondo o endereço
> como `vercelRelayUrl`. Na hora do envio, o relay tem precedência sobre o
> caminho de proxy.

### `strictProxy`: a diferença entre isolamento e melhor esforço

Cada pool carrega a bandeira `strictProxy`, e ela decide o que acontece quando o
proxy falha:

- **`strictProxy: true`** — a requisição falha: `Proxy required but failed`.
- **`strictProxy` ausente ou falso** — o `proxyFetch` registra um aviso e
  **refaz a requisição direto**, sem o proxy.

Essa queda para conexão direta é o que desfaz o arranjo inteiro: a conta que
você isolou sai pelo endereço do host no primeiro soluço de rede, e o único
rastro é um `console.warn` no log do gateway. **Se o propósito do vínculo é
manter as contas separadas, ligue `strictProxy` no pool.**

Medido no 9Router 0.6.5, as duas coisas se confirmaram: com a bandeira ligada e
o proxy parado, o chat respondeu `503` e o provedor não viu pedido nenhum; com
ela desligada, o chat foi atendido direto. O pool cujo teste falhou ficou inativo,
e dali em diante o pool sem a bandeira saiu direto com o proxy de volta ao ar.
A medição está em [Egress Testing](Egress-Testing-pt-BR.md).

### Como configurar

Pelas telas e pela API do próprio 9Router; o sincronizador não escreve nada
disso:

1. Cadastre cada saída como um pool, com `proxyUrl` preenchido e `isActive`.
2. Ligue `strictProxy` no pool, a menos que prefira vazar a falhar.
3. Na conexão, aponte `providerSpecificData.proxyPoolId` para esse pool.
4. Dê a cada conta o **seu próprio** pool. Duas contas no mesmo pool dividem
   endereço, que é justamente a situação da qual se quer sair.

A consulta de verificação está na seção em inglês, acima — vale igual.

## O que o painel mostra

Somente leitura, por conexão: **saída própria** (com o nome do pool), **divide o
endereço do gateway com N contas** (sem vínculo utilizável — e o aviso só
aparece a partir da segunda conta nessa situação, porque uma sozinha é a única
dona daquele endereço) ou **saída desconhecida** (instalação anterior aos campos
de proxy). O sincronizador nunca cria, edita nem apaga pool ou vínculo — quem
manda no roteamento é o gateway, o único que consegue de fato aplicá-lo a uma
requisição.

## O gateway irmão, para comparação

O [OmniRTKSync](https://github.com/pathbit/OmniRTKSync) documenta a mesma
ideia para o OmniRoute, que a guarda de outro jeito: um `proxy_registry` de
endereços, uma tabela `proxy_assignments` que os vincula por `scope` (`global`,
`provider`, `account`) e uma linha de `proxy_scope_rotation` por escopo. Lá, um
único proxy em `scope='account'` fixa o endereço daquela conta. Mesmo princípio,
armazenamento diferente.

## Tailscale: o que resolve e o que não resolve

- Um **exit node** dá ao host do gateway um endereço de saída estável — o do
  nó. É útil para ter um endereço conhecido em vez do que o provedor de internet
  entregar. Mas é **um endereço para o host inteiro**: com várias contas no
  mesmo gateway, todas continuam compartilhando. Exit node sozinho não separa
  contas.
- **Vários exit nodes** separam, desde que cada conta esteja vinculada a um
  deles — e o vínculo é exatamente o `proxyPoolId` acima. O Tailscale fornece os
  endereços; o 9Router decide qual conta usa qual.
- Para rotear por conta você ainda precisa de um endpoint HTTP/SOCKS por nó,
  cadastrado como pool próprio, como qualquer outra saída.

Vale o mesmo para qualquer origem de endereços — um VPS, um proxy residencial,
um segundo link. O que separa contas é o vínculo por conta, não a tecnologia que
produziu o endereço.

**Padrões razoáveis:** uma saída por conta quando várias contas do mesmo
provedor dividem um gateway; `strictProxy` ligado, para que um proxy com
problema falhe alto em vez de vazar; preferir **estabilidade a rotação** para
conta nomeada; e manter saída e conta na mesma região quando o provedor for
sensível a isso.
