# Associação de equipamentos no Water Network Auditor 1.19.7

## Abrir a revisão

1. Abra o projeto `.wna`, carregue suas fontes cadastradas no QGIS e abra ou execute a hipótese em **Analisar conectividade**.
2. Em **Investigar minha rede → Exportar modelo para WaterGEMS**, abra a etapa **Validação e exportação** e selecione **Revisar associações de equipamentos**.
3. Use **Sugerir associações** para analisar o inventário. O raio inicial é de 2 m. Em **Raio por tipo**, ajuste o padrão ou defina um valor para uma categoria. Volte a executar a busca para aplicar o novo raio.
4. Use **Equipamento no mapa** ou selecione a linha. Um duplo clique destaca o equipamento, a posição adotada e os Pipes relacionados. **Ver candidatas** lista as distâncias e identifica as projeções concorrentes. **Selecionar tubulação no mapa** e **Ajustar posição no mapa** permitem editar a proposta.
5. Escolha os lados de entrada e saída quando o equipamento for direcional. Use **Inverter orientação** no menu de contexto para trocar os lados. Revise com **Pré-visualizar** e use **Confirmar associação** para registrar a decisão. Em **Confirmar elegíveis em lote**, confira a quantidade antes de registrar coincidências geométricas inequívocas. O lote cobre toda a análise.
6. Use **Não associar** para manter o equipamento no inventário da hipótese com a atividade pretendida e a observação disponíveis. **Manter pendente** registra que a decisão ainda precisa de revisão. **Reverter** recupera o estado anterior da coleção para o equipamento selecionado. Revalide o pacote para conferir a cobertura por categoria.

## Como a busca decide

| Evidência | Resultado apresentado |
|---|---|
| Associação manual ou vínculo declarado no cadastro | Prioridade para a decisão existente |
| Um único nó resolvido na posição | Nó comum ou terminal, com os Pipes incidentes |
| Coincidência no interior de um único trecho | Proposta de posição intermediária |
| Projeção única no raio | Distância em metros e ponto projetado para conferência |
| Posições concorrentes, cruzamento, anel ou sobreposição | Revisão individual pelo mapa |
| Nenhuma posição adequada | Equipamento pendente no inventário |

A busca indexa os segmentos em CRS projetado em metros e trabalha sobre a execução aberta. O raio de pesquisa, a tolerância do grafo GIS e a tolerância do ModelBuilder são parâmetros independentes. A confiança descreve a evidência geométrica. Entrada, saída e presença física dependem dos dados e da revisão do usuário.

A confirmação em lote é reservada a coincidências inequívocas de reservatórios e tanques em nós, hidrantes, ventosas compatíveis e válvulas de isolamento. Equipamentos direcionais, projeções deslocadas, disputas de posição e trechos fora da execução são tratados individualmente. As propostas, os parâmetros e as decisões têm revisões distintas. Ao voltar a abrir o projeto, propostas de outra fotografia ficam no histórico. Uma referência GIS alterada exige nova revisão antes da materialização.

## Preparação para ModelBuilder

- **PRV, PSV, PBV, TCV, FCV e bomba** exigem dois trechos incidentes e orientação declarada. Em uma inserção intermediária elegível, a divisão acontece apenas no pacote exportado e conserva o comprimento geométrico e a referência ao Pipe original.
- **Hidrante** admite um nó terminal ou posição intermediária elegível. A **ventosa** segue a representação em série da preparação atual. **Reservatório** e **tanque** precisam de um nó compatível. O **registro de isolamento** mantém sua associação ao Pipe sem divisão. A documentação da Bentley detalha as representações de [válvulas de isolamento](https://bentleysystems.service-now.com/community?id=kb_article_view&sysparm_article=KB0016596) e [ventosas](https://bentleysystems.service-now.com/community?id=kb_article_view&sysparm_article=KB0015232).
- **Booster** permanece como composição. A busca oferece Pipes candidatos e lista equipamentos próximos no editor de composição. Cabe ao usuário declarar quais pertencem à instalação e identificar a sucção e o recalque.
- Os Pipes referenciam o Label efetivamente exportado em `MB_INICIO` e `MB_FIM` e registram seus tipos em `MB_TIPO_A` e `MB_TIPO_B`. Para novas decisões, o equipamento nodal pode ser identificado pelo seu próprio `WNA_UID`, com a chave de origem em `WNA_ORIG_UID`, `WNA_EQUIP_UID` no GeoPackage e `EQ_UID` no Shapefile. `WNA_VINCULOS_EQUIPAMENTOS.csv` vincula esse identificador ao nó técnico. `no_a` e `no_b` nos Pipes conservam as referências técnicas. Atualizações compatíveis podem conservar a identidade nodal já usada no pacote anterior.
- `WNA_EQUIPAMENTOS_INVENTARIO.csv` conserva coordenadas GIS, estado da associação, atividade pretendida e atributos de origem. A cobertura indica os tipos realmente preparados e as pendências de orientação, posição e atributos. A decisão de manter o equipamento isolado gera inventário, e a atividade pretendida permanece disponível para conferência. A Bentley exige duas pontas ativas para um Pipe ativo. [Regras de conectividade e atividade no WaterGEMS](https://bentleysystems.service-now.com/community?id=kb_article_view&sysparm_article=KB0059063).

O pacote é uma preparação para importação. O grafo GIS da hipótese, as camadas de origem e o banco WaterGEMS permanecem sob seus mecanismos de edição próprios. A importação nativa e o Active Topology devem ser conferidos na versão de destino do WaterGEMS.
