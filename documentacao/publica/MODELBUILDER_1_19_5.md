# Investigar conflitos sem solução imediata no ModelBuilder

Abra uma execução de conectividade salva. No exportador, valide o cadastro e escolha **Corrigir pendências → Resolver conexões conflitantes → Encontrar soluções**.

## Ler os resultados

- **Soluções aplicáveis** apresenta primeiro as propostas que resolvem a parte investigada, evitam novas críticas e preservam pelo menos um acesso a origem nas partes anteriormente alcançáveis.
- **Alternativas com restrições** mostra tentativas inconsistentes, inconclusivas ou com perda de acesso a todas as origens conhecidas em parte da rede. Uma proposta com esse impacto e sem novas críticas pode voltar ao editor por **Revisar esta proposta**. Confira a causa da perda antes de confirmar.
- **Simulações diagnósticas** reúne testes provisórios de tolerância, inferência ou Junctions. Seus resultados ficam fora do fluxo de aplicação.
- **Relações protegidas** explica os motivos de proteção e indica quais relações aparecem na cadeia ou no mesmo nó. Um duplo clique volta à relação, onde é possível consultar o mapa, o histórico e a posição. Para uma revisão divergente, use **Revisão vigente** na Conectividade e execute a hipótese atualizada.

A coluna **Justificativa** usa quebra de linha e altura variável. O painel inferior e a dica da célula conservam o texto completo. O **Resumo da busca** informa quantas simulações terminaram, quais críticas persistiram, quais surgiram e em que condições os subconjuntos elegíveis foram cobertos. Uma busca parcial ou restrita aos vínculos elegíveis deixa outras formas de correção em aberto.

## Investigar outras possibilidades

1. Use **Origem da união** para ver a cadeia entre as portas e as demais uniões reproduzidas no mesmo nó. **Localizar união** destaca as referências disponíveis. É possível abrir ligações listadas e conferir as decisões.
2. Clique em **Investigar outras possibilidades**. O simulador testa exceções de agrupamento entre extremidades específicas, combinações dessas exceções com relações explícitas do nó e revisões de posição ou participação escolhidas no editor. Para um anel geométrico, use **Prévia para anel** para conferir a materialização existente.
3. Confira o efeito local e os impactos na rede inteira. A exclusão de uma união automática entre duas portas pode desfazer outras uniões do grupo. Abra a alternativa no mapa e confira origens, componentes, equipamentos e Selection Sets.
4. Se a proposta corresponder à evidência disponível, use **Utilizar esta proposta**, calcule a prévia e confirme **Salvar decisões e recalcular conectividade**. Uma exceção é gravada apenas na nova hipótese. A tolerância da execução é mantida. A pendência só sai da fila ativa após a validação do cadastro completo.

As duas buscas têm limites ajustáveis e cancelamento cooperativo. A segunda explora um conjunto limitado de correções direcionadas. O diagnóstico é topológico e a importação nativa deve ser conferida no WaterGEMS.
