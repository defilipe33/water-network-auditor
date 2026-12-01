# ModelBuilder 1.19.6 — Uso dos Pipes e associação de equipamentos

Abra **Investigar minha rede → Exportar modelo para WaterGEMS** com uma execução de conectividade GIS. Para alterar a participação dos Pipes, escolha uma execução vinculada a uma revisão salva de hipótese.

## Gerenciar utilização das tubulações

Em **Atividade e conjuntos**, abra **Gerenciar utilização das tubulações**. Adicione Pipes clicando no mapa, usando a seleção atual do QGIS ou filtrando por ID GIS, Label, camada ou UID. Para concluir a captura múltipla, clique com o botão direito no mapa.

Selecione as linhas da tabela e grave cada dimensão conforme o cadastro e o cenário pretendido.

| Decisão | Efeito |
| --- | --- |
| Função | Classifica o Pipe como distribuição, adução, recalque, outra ou a definir. |
| Atividade pretendida | Registra ativo, inativo ou a definir para o pacote ModelBuilder. |
| Participação | Registra incluir, excluir ou manter na conectividade GIS. Use **Aplicar participação em hipótese derivada** para executar a mudança sob uma nova hipótese. |

O cadastro completo retém os Pipes inativos, isolados e excluídos da hipótese. No pacote, confira as colunas de função e atividade, a tabela **WNA_DECISOES_PIPES** e as minutas de atividade para uma alternativa explícita no WaterGEMS. O plugin grava a atividade pretendida e seus conjuntos no pacote. A aplicação de Active Topology ocorre no WaterGEMS, após conferir a alternativa.

A classificação do Pipe original vale para seus segmentos. Para registrar uma exceção, ative o modo por segmento. A exceção segue sua parte e seu intervalo e vale para recortes subsequentes contidos nesse intervalo. Revise o caso se a nova execução tiver um recorte que atravesse os limites da exceção. O duplo clique enquadra a seleção. O menu de contexto permite remover ou restaurar o estado da revisão anterior. **Criar conjuntos** registra os agrupamentos por função e atividade no catálogo do projeto.

## Associar equipamento à rede

Na etapa **Validação e exportação**, abra **Associar equipamento à rede**. A mesma ação está disponível no menu de contexto das pendências de equipamentos. Selecione o equipamento cadastral e o Pipe. A posição inicial vem da projeção sobre o Pipe selecionado. Use **Ajustar posição no mapa** para posicioná-lo em outro ponto da tubulação.

Confira as posições cadastral e adotada, o deslocamento e os segmentos previstos. Para equipamento direcional, declare entrada e saída. No interior de um segmento, a ponta A e a ponta B identificam os lados possíveis. A ordem dos vértices só identifica essas pontas. Em um nó existente, escolha os dois Pipes incidentes. Confira os campos e unidades do perfil e grave a associação para revalidar a preparação.

Quando a elegibilidade for confirmada, a preparação produz camadas próprias para os tipos selecionados no perfil. Pipes terminados em equipamento nodal referenciam o Label desse equipamento. Válvulas de isolamento usam a referência ao Pipe e conservam seu traçado. Reservoirs e Tanks requerem um vínculo a nó com atributos suficientes. A composição de um booster registra suas referências e situação em **WNA_COMPOSICOES_BOOSTER**.

Use **WNA_COBERTURA_MODELBULDER** para o resumo por categoria e **WNA_COBERTURA_EQUIPAMENTOS** para o motivo por equipamento. Os inventários auxiliares preservam os elementos incompletos, incluindo a posição GIS. Uma referência que mudou exige conferência e impede o reaproveitamento automático do vínculo. A validação de elegibilidade no QGIS é uma etapa da preparação. Confirme importação, orientação, referências e atributos no WaterGEMS da versão de destino.

## Pendências persistentes

Na fila de correções, confira a cadeia de uniões, as restrições de cada alternativa e as exceções locais disponíveis. Uma exceção modifica a hipótese derivada, com conferência do impacto em toda a execução.

Para um microsegmento virtual com o mesmo nó nas duas pontas, **Prévia de materialização** pode oferecer um corte interno que preserva o traçado, o comprimento e a continuidade do laço. A geometria deve ser simples e válida, as duas pontas devem estar dentro da tolerância de conferência do nó original e o novo nó deve estar em posição distinta. Essa correção fica registrada para a exportação e preserva o grafo da hipótese. Quando as condições falham, examine a união e revise a decisão física aplicável. O pacote informa as exclusões de uma exportação parcial autorizada.
