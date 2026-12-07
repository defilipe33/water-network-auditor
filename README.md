# Water Network Auditor — GIS & WaterGEMS

A **1.19.7** traz seleção cartográfica de Pipes, marcação em lote de conexões e uma ficha que distingue a revisão salva do resultado da execução. O perfil ModelBuilder pode omitir Pipes independentemente da conectividade GIS e da atividade pretendida. [Guia da versão 1.19.7](documentacao/publica/CONECTIVIDADE_E_MODELO_1_19_7.md).

A **1.19.6** registra função, atividade e participação dos Pipes, associa equipamentos à rede pelo mapa e acrescenta uma prévia de materialização para microsegmentos virtuais. [Guia de preparação para o ModelBuilder](documentacao/publica/MODELBUILDER_1_19_6.md).

A **1.19.5** explica buscas sem solução, permite investigar relações protegidas e testa correções localizadas antes de alterar a hipótese. [Guia de investigação e correção local](documentacao/publica/MODELBUILDER_1_19_5.md).

A **1.19.4** simula alternativas de correção topológica, compara o impacto na rede e mostra a cadeia de uniões entre as portas. [Guia do simulador de conexões](documentacao/publica/MODELBUILDER_1_19_4.md).

A **1.19.3** reúne no ModelBuilder as ligações que precisam de revisão, calcula uma prévia das decisões e atualiza a fila após executar e validar a hipótese derivada. [Guia da resolução de conexões conflitantes](documentacao/publica/MODELBUILDER_1_19_3.md).

A **1.19.2** acrescenta correção topológica guiada, destino editável, Labels de extremidade nas camadas de Pipes e preparação GIS de equipamentos por tipo. [Guia e diagnóstico técnico da 1.19.2](documentacao/publica/MODELBUILDER_1_19_2.md).

A **1.19.1** acrescenta validação por elemento, assistente em quatro etapas e Labels persistentes aos pacotes ModelBuilder. Também corrige a exportação de Selection Sets com datas do QGIS. [Guia e diagnóstico técnico da 1.19.1](documentacao/publica/MODELBUILDER_1_19_1.md).

A **1.19.0** introduziu a preparação de pacotes ModelBuilder, a conferência pós-importação por identificadores e a fila prioritária de cruzamentos GIS. [Guia do ModelBuilder e da revisão na 1.19.0](documentacao/publica/MODELBUILDER_E_CRUZAMENTOS_1_19_0.md).

A pré-release **1.18.3** integra os vereditos ao acompanhamento, inclui a auditoria de conexões repetidas e adiciona um catálogo de conjuntos materializados para preparar Selection Sets. [Guia da versão 1.18.3](documentacao/publica/CONEXOES_E_CONJUNTOS_1_18_3.md).

A pré-release **1.18.2** reuniu as investigações em uma hierarquia, introduziu a fila de revisão de conexões e incluiu a prévia do cadastro GIS para modelagem. O inventário da prévia inclui Pipes isolados e fora dos filtros da conectividade. [Guia da versão 1.18.2](documentacao/publica/CONSOLIDACAO_1_18_2.md).

A pré-release **1.18.1** acrescenta a [visão macro do abastecimento por origem](documentacao/publica/VISAO_MACRO_ORIGEM_1_18_1.md). A análise contabiliza a rede GIS alcançável por inteiro, organiza blocos e corredores de referência e permite exportar seleções com seus Pipes e Junctions.

A pré-release **1.18.0** acrescenta [salvamento explícito, revisão de conexões, traçados propostos e blocos GIS](documentacao/publica/EDICAO_TOPOLOGICA_1_18_0.md). O projeto preserva hipóteses e rascunhos, e a análise de blocos usa a fotografia de uma execução de conectividade.

A pré-release **1.17.2** melhora a [continuidade dos projetos `.wna`](documentacao/publica/CONTINUIDADE_PROJETOS.md). Organize projetos antigos, consulte execuções por hipótese e retome trabalhos salvos com seus filtros, seleção e mapa.

A pré-release **1.17.1** acrescenta [corredores GIS agrupados e uma visão dos trajetos até destinos distantes](documentacao/publica/CORREDORES_AGRUPADOS_GIS.md). A tabela e a árvore destacam sequências contínuas, ramificações e alternativas. Corredores e percursos podem ser exportados individualmente.

A pré-release **1.17.0** acrescenta a [análise de redes estruturantes sobre a topologia GIS](documentacao/publica/REDES_ESTRUTURANTES_GIS.md). O complemento identifica corredores, alternativas e dependências de origens, permite testar interrupções e recupera os trabalhos pelo projeto `.wna`.

Etapa 2 com [topologia GIS independente e projetos .wna](documentacao/publica/TOPOLOGIA_GIS_1_16_0.md), [hipóteses versionadas e simbologia na 1.16.1](documentacao/publica/REFINAMENTO_TOPOLOGIA_GIS_1_16_1.md) e [navegação e revisão cartográfica na 1.16.2](documentacao/publica/USABILIDADE_TOPOLOGIA_GIS_1_16_2.md).

Pré-release 1.15.2: [relevância das ocorrências GIS, fila de revisão, mapa e compatibilidade](documentacao/publica/RELEVANCIA_GIS_1_15_2.md). [Roadmap de topologia GIS e elementos complementares](documentacao/publica/ROADMAP_GIS_ELEMENTOS_COMPLEMENTARES.md).

Pré-release 1.15.1: [investigação GIS com detalhes, decisões individuais, estados mistos, mapa e histórico](documentacao/publica/INVESTIGACAO_GIS_1_15_1.md).

Pré-release 1.15.0 — Entrega 1: [Modelo GIS alimentando as análises, uso, testes e limitações](documentacao/publica/INTEGRACAO_MODELO_GIS_1_15_0.md). Topologia GIS independente e consolidação completa do histórico são entregas posteriores.


Otimização 1.14.2: [medições, arquitetura e limitações](documentacao/publica/DESEMPENHO_1_14_2.md).

Correção 1.14.1: [aparência clara e escura, capturas e validação](documentacao/publica/TEMAS_1_14_1.md).
Ferramenta Python/PyQGIS para auditar fronteiras espaciais, examinar a conectividade
de modelos Bentley WaterGEMS e acompanhar investigações técnicas no QGIS.

O fluxo de trabalho é **detectar → localizar → investigar → decidir → propor →
validar**. A ferramenta **não altera automaticamente modelos WaterGEMS ou dados GIS**.
Proximidade, cruzamento e pertencimento ao mesmo componente não comprovam conexão
hidráulica direta nem irregularidade operacional.

## Funcionalidades disponíveis

A pré-release **1.14.0 — Nova Interface** abre no [Quadro do Modelo](documentacao/publica/NOVA_INTERFACE_1_14_0.md), com Redes, Equipamentos, Áreas e Conectividade. A navegação reúne Preparar minha rede, Investigar minha rede e Meus trabalhos, com destaque temporário das fontes no mapa QGIS. Cadastro, revisões, investigação e exportações reutilizam os serviços existentes.

A pré-release **1.13.1** simplifica o [cadastro multifonte do Modelo GIS](documentacao/publica/MODELO_GIS_1_13_1.md). A navegação começa pela categoria e permite adicionar camadas em lote, revisar campos e compor filtros dentro da Central de Trabalho.

A pré-release **1.13.0** acrescenta o [Modelo GIS do Projeto](documentacao/publica/MODELO_GIS_PROJETO.md). Cadastre várias fontes por categoria, reutilize uma camada com filtros independentes e mantenha o mapeamento por fonte em revisões do projeto. O cadastro aceita configurações parciais e permite planejar a obtenção de Junctions.

A pré-release **1.12.1** refina as [telas internas e a referência espacial](documentacao/publica/REFINAMENTO_ESPACIAL_1_12_1.md): quatro etapas, sugestões e exemplos GIS, detalhes recolhíveis e salvamento técnico sem responsável, aceite formal ou anexo obrigatório. As barreiras de CRS, unidades, identidade e geometria permanecem.

A pré-release **1.12.0** acrescenta a [Central de Trabalho e preparação guiada](documentacao/publica/CENTRAL_E_FLUXO_GUIADO.md): projetos por UUID, requisitos verificados, retomada de operações, consulta topológica sem GIS, painel ou janela independente e seleção explícita de cenários. Os algoritmos existentes são preservados; aceitação humana continua pendente.

A versão **1.11.0** acrescenta [importação de Selection Sets do WaterGEMS](documentacao/publica/SELECTION_SETS_WATERGEMS.md), preservando nomes, membros e a hierarquia por IDs quando disponível; camadas persistentes, filtros, histórico, comparação e relatórios. Queries não interpretadas permanecem com composição não verificada.

A versão **1.10.0** acrescenta [ilhas sem caminho até origens configuradas](documentacao/publica/ILHAS_SEM_ORIGEM.md): busca multiorigem estrutural e dirigida com restrições, inventário, mapa, diagnósticos, histórico, exportação e comparação conservadora. Redes extensas também são investigadas; ausência de caminho não comprova desabastecimento.

A versão **1.9.0** acrescenta [restrições de percurso nos corredores alimentadores](documentacao/publica/RESTRICOES_CORREDORES.md): permitir, evitar ou bloquear equipamentos; exceções, hipóteses manuais de estado, perfis e comparação. Não modifica o grafo original ou o WaterGEMS.

A versão **1.8.1** simplifica relatórios offline, identifica Queries por tipo e acrescenta **RESOLVIDO** como acompanhamento independente. Veja o [guia de uso, persistência e aceitação](documentacao/publica/RELATORIOS_QUERIES_ACOMPANHAMENTO.md). O resultado técnico e as prioridades permanecem preservados.

A versão **1.8.0** oferece [exportação completa de corredores, catálogo organizado e relatórios ilustrados](documentacao/publica/EXPORTACAO_CATALOGO_RELATORIOS.md).

A versão **1.7.0** oferece [caminhos entre Junctions, corredores alimentadores e recuperação de análises salvas](documentacao/publica/CORREDORES_E_RECUPERACAO.md). Pontes são uma análise separada; participação em rotas não representa vazão.

A versão **1.6.0** acrescenta [locais manuais de investigação e conjuntos de redes](documentacao/publica/LOCAIS_MANUAIS_E_REDES.md), com histórico, revisão de seleções e exportação técnica para conferência de Selection Sets. Não altera o modelo WaterGEMS.

A versão **1.5.0** oferece [resultado da análise sem exigências formais e filtros genéricos](documentacao/publica/ANALISE_OPERACIONAL_E_FILTROS.md): atributos GIS/WaterGEMS, grupos E/OU, relações por polígonos e prioridade de trabalho. O histórico anterior é preservado.

A versão **1.4.1** corrige os sinais dos botões de exportação e mantém o acompanhamento
de atividades. Veja a [correção e roteiro de validação](documentacao/publica/CORRECAO_EXPORTACAO_1_4_1.md).

A versão **1.4.0** acrescenta [recuperação de janelas e acompanhamento compartilhado](documentacao/publica/JANELAS_E_ATIVIDADES.md),
reutilizando os workers e preservando as guardas de saída e os resultados anteriores.

A versão **1.3.1** corrige o contrato de encerramento do QGIS, centraliza a resolução
de pendências e refina a navegação e o registro rápido. Consulte o
[guia de estabilidade, roteiro de aceitação e plano de finalização](documentacao/publica/ESTABILIDADE_E_FINALIZACAO.md).

- Múltiplas redes e limites, com campos e modos de análise configuráveis.
- Transição entre regiões e perímetro individual, inclusive áreas aninhadas/sobrepostas.
- Travessias, tangências, extremidades, coincidências, continuidades potenciais e ambiguidades.
- Eventos individuais preservados e agrupamento conservador em locais de investigação.
- Interface PyQt, seleção cruzada e painéis de evidências e diagnósticos no mapa.
- Leitura SQLite somente leitura, cenários/alternativas, directed nodes e componentes.
- Perspectivas ESTRUTURAL e TODAS_VALVULAS_ABERTAS, com restrições documentadas.
- Bases topológicas persistentes, snapshots consistentes, versões e comparação de conteúdo.
- Integração GIS × WaterGEMS por correspondências explicitamente verificadas.
- Revisões, conclusões, propostas sem execução automática e histórico persistente.
- Exportações GPKG, SHP e XLSX; tabelas técnicas JSON/CSV conforme a operação.

## Requisitos

Ambiente validado: **Windows 64 bits, QGIS 3.44.15-Solothurn / Python 3.12**.
Utilize o Python do QGIS: um Python independente normalmente não contém PyQGIS.
São utilizados PyQt, NetworkX e openpyxl, além das bibliotecas padrão. Veja
[dependências e atribuições](THIRD_PARTY_NOTICES.md). Verifique a disponibilidade
no seu ambiente antes de instalar dependências; o complemento não instala pacotes.

## Instalar o complemento

Este repositório contém os fontes; o ZIP é gerado localmente, sem modelos ou dados.
Na raiz do clone, execute com o Python do QGIS:

```text
python testes/empacotar_plugin.py dist/WaterNetworkAuditor.zip
```

O diretório `dist` precisa existir. No Windows, o comando pode ser executado no
OSGeo4W Shell da instalação QGIS. Não use um Python sem os módulos do QGIS para
executar a aplicação ou a suíte de processamento.

No QGIS: **Complementos → Gerenciar e instalar complementos → Instalar a partir
do ZIP**. Selecione o arquivo gerado e habilite **Auditoria de Redes — GIS &
WaterGEMS**. Abra pelo ícone ou menu e escolha a pasta de trabalho.
Não é necessário configurar manualmente PYTHONPATH ou utilizar o console QGIS.
Após atualizar um complemento cujas bibliotecas já foram carregadas, reinicie o QGIS.

## Uso inicial

Abra a **Central de Trabalho** pelo menu do complemento. Crie ou selecione um
projeto e use **Preparação guiada** ou os grupos de tarefas. A recomendação indica
o próximo requisito pendente; GIS e WaterGEMS podem ser preparados em qualquer
ordem. **Retomar última base do projeto** recupera a referência salva após conferir
o arquivo. Para seguir pelo formulário original, use **Nova auditoria GIS**.

1. Carregue no QGIS suas camadas autorizadas de rede e limites.
2. Escolha **NOVA AUDITORIA**, selecione redes, polígonos, campos e modos por camada.
3. Confirme CRS métrico e tolerâncias, execute e examine os resultados temporários.
4. Salve um GPKG novo para continuar posteriormente. Entradas concluídas ficam protegidas.
5. **CONTINUAR AUDITORIA** recupera resultados; **REGERAR LOCAIS** refaz apenas o
   agrupamento; **REPROCESSAR AUDITORIA** permite mudanças que afetam eventos.

Para integrar um modelo, use **ANALISAR COM WATERGEMS…** a partir de uma auditoria
concluída. Selecione um `.wtg.sqlite` salvo, nome amigável, projeto, cenário e
perspectiva. **Criar nova versão persistente…** produz a fotografia topológica.
CRS e unidades exigem evidência explícita; não são deduzidos pelo nome do município.

**ABRIR BASE WATERGEMS EXISTENTE…** permite consultar sem o modelo original.
**ATUALIZAR BASE WATERGEMS…** compara o conteúdo e cria uma versão nova quando
necessário, mantendo a anterior. O catálogo identifica bases por UUID, permite
filtros e relocalização de arquivos; nomes de arquivos não constituem identidade.

Escolha os campos GIS a confrontar com Label WaterGEMS. A prova exige unicidade
bilateral e compatibilidade geométrica; candidatos ambíguos não são escolhidos
automaticamente. A investigação resultante conserva as versões exatas de origem.

No painel, selecione uma ocorrência e consulte mapa, resumo e detalhes expansíveis.
Em **RESULTADO DA ANÁLISE**, escolha um resultado e salve, ou escreva somente uma
observação. Motivo é opcional; responsável, fonte e evidência não são exigidos. Use
Salvar e próxima para continuar a lista filtrada. Propostas opcionais e registros
anteriores permanecem em HISTÓRICO E PROPOSTAS.
`VERIFICADO` não significa problema corrigido; `APLICACAO_INFORMADA` apenas declara
uma intervenção externa. Reabra a mesma investigação pelo catálogo para continuar.

## Arquitetura e documentação

```text
complemento_qgis/auditoria_redes/  # classFactory, metadados, ícone e ciclo do plugin
scripts/auditoria_aplicacao/      # fluxo unificado, catálogo e consulta
scripts/auditoria_fronteiras/     # geometria, agrupamento, GUI, revisão e exportação
scripts/auditoria_topologica_watergems/ # leitor, grafo, integração, decisões e bases
testes/                          # fixtures sintéticas e testes PyQGIS
documentacao/publica/            # documentação revisada para publicação
```

- [Uso e instalação](documentacao/publica/USO.md)
- [Arquitetura geométrica](documentacao/publica/ARQUITETURA_GEOMETRICA.md)
- [Arquitetura topológica](documentacao/publica/ARQUITETURA_TOPOLOGICA.md)
- [Integração, diagnósticos e decisões](documentacao/publica/INTEGRACAO_DECISOES.md)
- [Persistência e versionamento](documentacao/publica/PERSISTENCIA_VERSIONAMENTO.md)
- [Desenvolvimento, testes e validação manual](documentacao/publica/DESENVOLVIMENTO.md)
- [Histórico técnico publicável](documentacao/publica/HISTORICO.md)
- [Roadmap de engenharia](documentacao/Roadmap_01_Processo_Topologia_WaterGEMS.pdf)
- [Roadmap de ferramentas](documentacao/Roadmap_02_Desenvolvimento_Ferramentas_WaterGEMS.pdf)

Os roadmaps são registros de planejamento datados. Funcionalidades planejadas não
devem ser confundidas com a lista implementada acima. Documentos operacionais e
exemplos reais são mantidos fora desta distribuição pública.

## Testes

Com o Python do QGIS, na raiz do clone:

```text
python -m unittest discover -s testes -p "test_*.py" -v
```

As fixtures são geradas em memória ou temporários, sem distribuição de cadastro real.
A execução offscreen verifica processamento e widgets, mas não substitui aceitação
interativa. O empacotador valida a composição do ZIP por manifesto SHA256.
Na preparação pública, os [419 testes da cópia limpa passaram](documentacao/publica/VALIDACAO_PUBLICACAO.md).
Instruções para revisão de publicação: [segurança](SECURITY.md).

## Limitações atuais

A versão 1.3.0 acrescenta [registros investigativos simples e organização de camadas](documentacao/publica/FLUXO_INVESTIGATIVO.md),
com fechamento automático do assistente espacial, anotações/preliminares e grupos por execução.

A versão 1.2.1 corrige a [inicialização e recuperação do catálogo de bases](documentacao/publica/RECUPERACAO_CATALOGO.md),
incluindo abertura do assistente com índice vazio e preservação das bases existentes.

Na versão 1.2.0, [Validar referência espacial do WaterGEMS](documentacao/publica/VALIDACAO_ESPACIAL.md)
detecta metadados, recomenda campos GIS, testa unidades e compara geometrias em um
assistente. A aprovação técnica gera evidência persistente e nova versão da base.

O [guia de usabilidade e validação espacial](documentacao/publica/USABILIDADE_CRS.md)
documenta as tabelas de inspeção, dimensionamento das janelas e confirmação de CRS/unidades.

- ESTADOS_DO_CENARIO permanece bloqueado; estados iniciais não são estados simulados.
- Bombas e retenções mantêm restrições próprias; válvulas abertas não comprovam operação.
- Sem CRS/unidades comprovados, integração espacial e SHP real permanecem bloqueados.
- Extração e análise completa ainda exigem memória e espaço proporcionais ao modelo.
- Fontes GIS movidas podem exigir relocalização antes de repetir a prova cadastral.
- A validação desktop anterior verificou ações pela API em perfil isolado; a aceitação
  por cliques e o encerramento normal do processo permanecem verificações manuais.
- Associação espacial genérica de equipamentos aos locais e telemetria seguem no roadmap.

## Segurança, colaboração e licença

Dados operacionais, modelos, resultados, credenciais e configurações pessoais não
fazem parte do repositório. `.gitignore` é uma proteção adicional, não substitui
revisão de conteúdo/histórico. Originais locais não são apagados ao serem ignorados.

Consulte [CONTRIBUTING.md](CONTRIBUTING.md) e [SECURITY.md](SECURITY.md).
**Ainda não foi definida uma licença para este projeto.** A disponibilidade pública
do código não equivale a uma concessão de licença open-source. Dependências e
referências de terceiros conservam seus próprios direitos e condições.


## Exportação, catálogo e relatórios — 1.8.0

Corredores completos, Queries, gestão reversível e relatório ilustrado offline.
[Guia, privacidade, requisitos e roteiro de validação](documentacao/publica/EXPORTACAO_CATALOGO_RELATORIOS.md).


[Modelo GIS 1.14.3: filtros visuais, amostras, identificação e conexões declaradas](documentacao/publica/AJUSTES_GIS_1_14_3.md).
