# Water Network Auditor 1.19.7 — Consolidação da investigação cartográfica

## Criar uma conexão

Em **Analisar conectividade → Conexões e continuidade da rede**, use **Adicionar conexão entre tubulações** para registrar uma relação direta. Use **Criar tubulação de interligação** para desenhar um Pipe complementar. Os dois editores oferecem seleção cartográfica.

Quando o clique atingir vários Pipes, percorra o seletor com as setas do teclado ou com o mouse. O contorno temporário acompanha a opção em foco. **Escolher** confirma a candidata e **Cancelar** volta à seleção. **Localizar no mapa** centraliza a candidata quando necessário. Origem, ID, Label, distância e atributos disponíveis aparecem no seletor.

O nome de apresentação de uma conexão manual recebe `_USR`. A procedência fica em um campo independente da interpretação, do acompanhamento e da participação. Uma candidata geométrica confirmada continua com procedência **Inferência**. Use o filtro **Conexões propostas pelo usuário** para localizar relações manuais. Nomes informados e UUIDs de origem são preservados.

## Consultar o alcance das origens

Abra uma execução salva e selecione **Consultar alcance da origem** em **Analisar conectividade**. O comando também está disponível na visão macro de abastecimento. Escolha uma origem pelo mapa ou pela lista. Os modos comparam duas origens ou mostram as áreas com uma, múltiplas ou nenhuma origem no conjunto salvo.

A consulta usa componentes já calculados. Ela apresenta hipótese, revisão, execução, Pipes físicos, segmentos, nós, comprimento, componentes e origens compartilhadas. Se uma relação ou a hipótese mudar, a referência à fotografia anterior continua visível. O resultado descreve alcance estrutural potencial. O abastecimento efetivo depende das condições hidráulicas e operacionais.

## Conferir uma intervenção

Use **Destacar intervenções da rede** na tela de conectividade. A tabela permite filtrar operações, consultar um elemento pelo mapa, destacar uma categoria e examinar o registro com valores anteriores e posteriores. Abra o editor da relação, o gerenciador de equipamentos ou o gerenciador de Pipes para continuar a revisão do registro correspondente.

| Campo | Conteúdo |
| --- | --- |
| `WNA_MODIF` | `1` quando há evidência de aplicação na fotografia ou exportação usada. `0` nos demais estados. |
| `WNA_ORIGEM` | `CADASTRO`, `INFERENCIA`, `USUARIO` ou `DERIVADA`. |
| `WNA_ACAO` | Operação resumida. `MULTIPLAS` indica que o UID do elemento aparece em mais de uma operação. |
| `WNA_ESTADO` | `SUGERIDA`, `PENDENTE`, `CONFIRMADA`, `APLICADA`, `REVERTIDA` ou `INVALIDADA`. |
| `WNA_INTREV` e `WNA_INTHIP` | Revisão da intervenção e hipótese de referência. Os aliases legados `WNA_REV` e `WNA_HIP` continuam reservados ao contexto de exportação. |
| `WNA_REF` | UID da intervenção de referência. A tabela `WNA_INTERVENCOES` permite buscar o UID e consultar as demais operações pelos elementos envolvidos. |

As exportações da conectividade, a prévia topológica e o pacote ModelBuilder incluem procedimentos e referências de rastreabilidade. O GeoPackage inclui a tabela de intervenções. As saídas em Shapefile incluem a tabela em CSV e o dicionário de atributos. O inventário mantém colunas e valores de origem disponíveis, inclusive quando um campo precisa ser qualificado para evitar colisão. Para uma fotografia antiga cuja fonte mudou, a recuperação de atributos exige correspondência pela identidade da feição preservada.

## Revisar equipamentos

A consolidação inclui busca automática de posições para equipamentos, revisão pelo mapa, confirmação em lote de evidências inequívocas, rejeição reversível e preparação dos nós hidráulicos para ModelBuilder. [Guia de associações de equipamentos](ASSOCIACOES_EQUIPAMENTOS_1_19_7.md).
