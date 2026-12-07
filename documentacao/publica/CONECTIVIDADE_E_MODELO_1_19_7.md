# Conectividade e preparação ModelBuilder na versão 1.19.7

## Consultar e marcar conexões

Em **Investigar minha rede → Analisar conectividade → Conexões e continuidade da rede**, filtre a categoria e abra **Marcação em lote**. Escolha página atual, filtro completo ou linhas selecionadas. **Marcar somente confirmadas** e **Marcar somente verificadas** também desmarcam as outras relações elegíveis no escopo escolhido. As mudanças entram no rascunho e o último lote pode ser desfeito enquanto a revisão está em edição.

**Aplicar na hipótese** inclui a interpretação cadastrada. Uma relação marcada como **Sem conexão** continua sendo uma decisão de separação. Candidatas sem decisão possuem ficha própria e ficam fora da marcação em lote.

Use **Consultar elemento no mapa** para abrir a linha correspondente. O painel conserva o filtro quando ele contém a relação e ajusta a página conforme a ordenação. Se o filtro ocultar a relação, o painel abre todas as categorias. **Revisar conexão pelo mapa** também abre a ficha de edição. Em um resultado de componente, use **Abrir conexões do resultado** para consultar candidatas e relações que envolvem suas tubulações.

## Criar e revisar pelo mapa

Clique em **Nova conexão pelo mapa**, escolha os pontos nos Pipes e conclua com o botão direito. Quando várias geometrias estiverem próximas, escolha pela camada, pela identificação e pela posição. O editor mostra as posições e permite reposicionar ou remover um ponto antes de salvar. Esc restaura os pontos anteriores da captura.

Uma conexão direta registra uma continuidade topológica entre Pipes existentes. Para acrescentar um traçado físico, use **Criar tubulação de interligação**. Quando há dois pontos distintos na ficha, é possível reaproveitá-los como as extremidades desse traçado. Aplique somente a interpretação que corresponde à evidência disponível. A eventual divisão no interior de um Pipe ocorre virtualmente no grafo. A origem de uma decisão derivada de candidata continua registrada quando seus pontos são alterados.

A ficha distingue a revisão cadastrada, a participação no rascunho, a revisão da hipótese salva e a execução aberta. Uma execução pode ter aplicado uma revisão anterior. **Sem conexão respeitada** indica que as portas ficaram separadas na representação topológica. Se outra regra fez as portas convergirem no mesmo nó, a ficha indica incompatibilidade. Em execuções novas, a ficha mostra o efeito observado sobre os componentes no momento em que a regra explícita foi aplicada. Uma união pode confirmar continuidade sem reduzir a quantidade de componentes quando já existe outro caminho.

## Gerenciar participação dos Pipes

Em **Exportar modelo para WaterGEMS → Atividade e conjuntos → Gerenciar participação das tubulações**, use **Selecionar tubulações no mapa**. Clique para adicionar ou retirar Pipes e conclua com o botão direito. O retângulo inclui as feições que o intersectam. O gerenciador também aceita a seleção atual do QGIS, filtros e conjuntos. A tabela conserva as chaves técnicas, permite o duplo clique para enquadrar e oferece reversão pelo menu de contexto.

Por padrão, a decisão representa o Pipe físico. A opção de exceções por segmento limita a função, a exportação ou a atividade a intervalos identificáveis. Para escolher o escopo do pacote diretamente pelo mapa, selecione **Tubulações selecionadas no mapa** na primeira etapa do assistente.

| Controle | Contexto |
| --- | --- |
| Participação na conectividade | Registre a intenção e derive uma hipótese para recalcular. As execuções anteriores conservam sua fotografia. |
| Exportação ModelBuilder | Grave uma revisão do perfil. O cadastro completo inclui todos os Pipes por padrão. |
| Atividade pretendida | Grave uma revisão do perfil do modelo de destino. Um Pipe inativo pode ser exportado. |
| Função | Registre a classificação cadastral por Pipe ou por segmento. |

O botão **Gravar decisões da seleção** altera apenas os campos escolhidos e grava uma revisão do perfil se a exportação ou a atividade tiver mudado. Decisões de atividade da 1.19.6 continuam disponíveis como valores anteriores quando o perfil não fornece uma atividade específica. Na validação, confira os avisos sobre equipamentos, interligações e membros de conjuntos ligados a Pipes omitidos. O CSV **WNA_PIPES_OMITIDOS** registra cada omissão planejada, seus identificadores, sua situação na hipótese e a justificativa. A ausência em um pacote não autoriza excluir ou desativar um Pipe no modelo de destino. A atividade pretendida continua sendo uma instrução para conferência no WaterGEMS.

## Atividade pretendida e atributos originais

O campo textual **WNA_ATIVO** conserva seu contrato. O campo inteiro **WNA_ATV_MB** usa 1 para Ativo, 0 para Inativo e NULL para A definir. A validação sinaliza Pipes que participam da conectividade e estão previstos como inativos, assim como Pipes fora da análise previstos como ativos. O cadastro completo preserva os dois casos. A exportação do pacote prepara as minutas `MINUTA_ATIVIDADE_*` por WNA_UID. Confirme a alternativa de Active Topology no WaterGEMS antes de aplicar as decisões. Na documentação da Bentley, o modo por seleção usa a ferramenta Active Topology Selection e o modo por consulta está disponível a partir da versão 2024. [Bentley Active Topology Management](https://bentleysystems.service-now.com/community?id=kb_article_view&sysparm_article=KB0014397).

As camadas de Pipes, nós e equipamentos do pacote incluem os campos GIS originais que o formato pode representar. Conflitos de nomes com campos calculados ou com nomes de outras fontes recebem nomes qualificados. Segmentos derivados recebem os atributos do Pipe cadastral e seus próprios campos calculados de comprimento e extremidades.

O **WNA_DICIONARIO_ATRIBUTOS.json** informa nome original, fonte, tipo, coluna de destino e limites de representação. A tabela **WNA_REFERENCIAS_ATRIBUTOS.csv** liga cada feição do pacote ao registro original em **inventario_cadastral.csv**. Esses arquivos mantêm valores que excedem os limites do DBF, datas com hora, estruturas e outras representações auxiliares. O GeoPackage traz as tabelas correspondentes. A origem é identificada inclusive quando campos homônimos de duas camadas têm significados diferentes.
