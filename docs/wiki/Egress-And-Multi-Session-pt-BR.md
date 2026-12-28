# Várias sessões numa conta: de onde sai o tráfego

[English](Egress-And-Multi-Session.md) | Português (Brasil) | [Español](Egress-And-Multi-Session-es.md)

Provedores permitem que uma conta tenha várias sessões ao mesmo tempo. O que dá
problema não é a quantidade de sessões — é **como elas aparecem de fora**.
Quando um gateway distribui várias contas por uma única máquina, todas essas
contas mostram o mesmo endereço de origem, e é esse padrão que chama atenção.

Esta página documenta o que o **9Router** já oferece para controlar isso e o que
o sincronizador mostra a respeito. Cada campo abaixo foi lido da imagem
`decolua/9router` em execução e do seu código-fonte —
`src/lib/network/connectionProxy.js` e `open-sse/utils/proxyFetch.js`. Nada aqui
é uma afirmação sobre a política de qualquer provedor, que não temos como
verificar e não repetimos.

---

## O que o 9Router modela

Os endpoints de saída ficam na tabela **`proxyPools`** e o vínculo fica
**dentro da conexão**, em `providerSpecificData`:

| Campo | O que faz |
| --- | --- |
| `proxyPoolId` | Por qual pool esta conexão sai. O literal `"__none__"` significa *desativado explicitamente*. |
| `connectionProxyEnabled` | O interruptor legado, por conexão. |
| `connectionProxyUrl` | O endereço legado, por conexão, usado quando nenhum pool resolve. |
| `connectionNoProxy` | Hosts a alcançar direto, sem passar pelo proxy. |

### Como o endereço é escolhido de fato

O `resolveConnectionProxyConfig()` decide, nesta ordem:

1. **`proxyPoolId` definido e pool utilizável** — a linha do pool precisa ter
   `isActive === true` *e* um `proxyUrl` não vazio. Vence a URL do pool.
2. **Caso contrário, cai nos campos legados** da conexão
   (`connectionProxyEnabled` + `connectionProxyUrl`).
3. **Caso contrário, nenhum proxy** — o pedido sai pelo endereço do próprio
   host.

Duas consequências que vale conhecer antes de confiar nisso:

> **Um pool inativo, apagado ou com `proxyUrl` vazio não é usado.** Sem
> `strictProxy`, a conexão cai em silêncio para os campos legados e, se eles
> estiverem vazios, aquela conta volta a dividir o endereço do host. No 9Router
> 0.6.5, uma conexão vinculada a um pool inativo com `strictProxy` ligado
> respondeu `503`, `Proxy required but none resolved`. Vincular um pool não
> basta — o pool precisa estar utilizável.

> **Pools do tipo `vercel`, `cloudflare` ou `deno` não são proxies HTTP.** São
> relays aplicados pela reescrita da URL base, e o resolvedor devolve
> deliberadamente `connectionProxyEnabled: false` para eles, expondo o endereço
> como `vercelRelayUrl`. Na hora do pedido, ele tem precedência sobre o caminho
> de proxy.

### `strictProxy`: a diferença entre isolamento e melhor esforço

Cada pool carrega uma flag `strictProxy`, e ela decide o que acontece quando o
proxy falha:

- **`strictProxy: true`** — o pedido falha: `Proxy required but failed`.
- **`strictProxy` ausente ou falso** — o `proxyFetch` registra um aviso e
  **refaz o pedido direto**, sem o proxy.

É essa queda para a conexão direta que desfaz o arranjo inteiro: a conta que
você isolou sai pelo endereço do host no primeiro soluço de rede, e o único
rastro é um `console.warn` no log do gateway. **Se o propósito do vínculo é
manter as contas separadas, ligue `strictProxy` no pool.**

Medido no 9Router 0.6.5, as duas coisas se confirmaram: com a flag ligada e o
proxy parado, o chat respondeu `503` e o provedor não viu pedido nenhum; com ela
desligada, o chat foi atendido direto. Um pool cujo teste falhou ficou inativo,
e dali em diante um pool sem a flag saiu direto com o proxy de volta ao ar. A
medição está em [Teste de saída de rede](Egress-Testing-pt-BR.md).

### Como configurar

Pelas telas e pela API do próprio 9Router — o sincronizador nunca escreve aqui:

1. Cadastre cada saída como um pool, com o `proxyUrl` e `isActive` ligado.
2. Ligue `strictProxy` no pool, a menos que você prefira vazar a falhar.
3. Na conexão, aponte `providerSpecificData.proxyPoolId` para esse pool.
4. Dê a cada conta o **próprio** pool. Duas contas no mesmo pool dividem um
   endereço, que é justamente a situação da qual você quer sair.

Verificação, sem sair da máquina:

```sql
SELECT c.name AS account,
       CASE
         WHEN COALESCE(NULLIF(json_extract(c.data,'$.providerSpecificData.proxyPoolId'),''),'__none__') = '__none__'
           THEN CASE WHEN json_extract(c.data,'$.providerSpecificData.connectionProxyEnabled') = 1
                      AND NULLIF(json_extract(c.data,'$.providerSpecificData.connectionProxyUrl'),'') IS NOT NULL
                     THEN 'legacy (URL on the connection)'
                     ELSE 'SHARED (leaves through the host)' END
         WHEN p.id IS NULL   THEN 'pool missing -> SHARED'
         WHEN p.isActive = 0 THEN 'pool inactive -> not used'
         WHEN NULLIF(json_extract(p.data,'$.proxyUrl'),'') IS NULL
                             THEN 'pool has no URL -> not used'
         ELSE 'bound'
       END AS situation
FROM providerConnections c
LEFT JOIN proxyPools p
       ON p.id = json_extract(c.data,'$.providerSpecificData.proxyPoolId')
ORDER BY c.name;
```

Toda linha que diz `SHARED` sai pelo mesmo endereço que as outras.

---

## O que o sincronizador mostra

O painel mostra o vínculo **somente para leitura**, por conexão:

- **saída própria** — a conta tem o próprio pool, e o painel diz o nome dele;
- **divide o endereço do gateway com N contas** — não há vínculo utilizável. O
  aviso só aparece a partir da **segunda** conta nessa situação: uma conta
  sozinha é a única dona daquele endereço, e não há o que sinalizar;
- **saída desconhecida** — a instalação é anterior aos campos de proxy.

O sincronizador nunca cria, edita nem apaga um pool ou um vínculo. Ele lê e diz
o que achou. O roteamento continua sendo do gateway, o único componente que
consegue de fato aplicá-lo a um pedido.

---

## O gateway irmão, para comparação

O [OmniRTKSync](https://github.com/pathbit/OmniRTKSync) documenta a mesma ideia
para o OmniRoute, que a guarda de outro jeito: um `proxy_registry` de endpoints,
uma tabela `proxy_assignments` que os vincula por `scope` (`global`, `provider`,
`account`) e uma linha de `proxy_scope_rotation` por escopo. Lá, um único proxy
em `scope='account'` fixa o endereço daquela conta. Mesmo princípio,
armazenamento diferente — veja a versão desta página naquele repositório.

---

## Tailscale: o que resolve e o que não resolve

O Tailscale é um jeito de *obter* endereços de saída; ele não substitui o vínculo
acima.

- Um **exit node** dá ao host do gateway um endereço de saída estável — o do nó.
  É útil quando você quer um endereço conhecido e estável em vez do que o seu
  provedor de internet entregar. Mas é **um endereço para o host inteiro**: com
  várias contas no mesmo gateway, todas continuam dividindo esse endereço. Um
  exit node sozinho não separa contas.
- **Vários exit nodes** separam, mas só se cada conta estiver vinculada a um
  diferente — e o vínculo é exatamente o `proxyPoolId` acima. O Tailscale
  fornece os endereços; o 9Router decide qual conta usa qual.
- `--advertise-exit-node` mais `--exit-node` são ajustes por host. Para rotear
  por conta, você ainda precisa de um endpoint HTTP/SOCKS por nó, cadastrado
  como pool próprio, como qualquer outra saída.

Vale o mesmo para qualquer fornecedor de endereços — um VPS, um proxy
residencial, um segundo link. A parte que separa contas é o vínculo por conta,
não a tecnologia que produziu o endereço.

### Padrões razoáveis

- Uma saída por conta quando várias contas do mesmo provedor estão no mesmo
  gateway.
- `strictProxy` ligado, para que um proxy com problema falhe alto em vez de
  vazar.
- Prefira **estabilidade a rotação** para uma conta nomeada: uma conta cujo
  endereço muda a cada poucos minutos parece menos uma pessoa, não mais.
- Mantenha a saída e a conta na mesma região quando o provedor for sensível à
  região.
