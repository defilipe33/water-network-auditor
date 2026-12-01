# Simulador de soluções topológicas no ModelBuilder

## Como usar

1. Abra uma execução de conectividade salva e valide o cadastro em **Exportar modelo para WaterGEMS**.
2. Selecione uma pendência de Pipe em **Corrigir pendências → Resolver conexões conflitantes** e clique em **Encontrar soluções**.
3. Compare as colunas de situação e críticos. Selecione uma linha para ver os detalhes e o mapa, onde **+** marca ligações mantidas e **−** marca ligações fora da nova hipótese. Use **Fixar para comparação** e **Alternar destaque** para comparar com outra linha.
4. Use **Origem da união** para consultar a cadeia de regras e portas que o motor reproduziu. Uma Junction cadastrada, a inferência de extremidades, ligações explícitas, posições coincidentes ou vínculos de tubulações complementares podem aparecer nessa cadeia.
5. Clique em **Utilizar esta proposta** para preencher o editor. Confira as decisões, calcule a prévia e confirme **Salvar decisões e recalcular conectividade** para criar a hipótese derivada. A ocorrência só sai da fila como resolvida depois da revalidação do cadastro completo.

## Critérios da busca

O simulador carrega uma vez o inventário da fotografia e recalcula alternativas com o motor GIS. Primeiro reproduz a configuração existente. Para até cinco ligações elegíveis, testa os subconjuntos de inclusão, além de hipóteses de posição e nó comum aplicáveis. Ligações com revisão divergente, referência incompatível, veredito pendente ou separação registrada são mantidas como estão para revisão explícita. A busca pode sugerir excluir uma ligação da hipótese. O veredito cadastral só muda por decisão do usuário.

As propostas válidas são ordenadas primeiro pela ausência de novas críticas e pela preservação de ligações verificadas. Em seguida, considera-se a mudança de acesso às origens, as separações ou uniões de componentes e as alterações de relações, Pipes e segmentos. Os detalhes mostram avisos novos, quantidade de nós e segmentos, acesso perdido ou ganho por origem e referências a equipamentos e conjuntos que podem exigir conferência.

Se todas as escolhas de relações testadas permanecerem inconsistentes, a ferramenta pode testar, em memória, uma separação local, a desativação da inferência de pontas, a influência de Junctions ou uma tolerância de zero para comparação. Esses testes usam a rede inteira e ficam disponíveis como diagnóstico. Mudanças de regra precisam ser revisadas na conectividade antes de gerar uma nova execução.

Com grupos maiores, a busca prioriza manter ou excluir ligações isoladas e testa pares próximos na ordem da busca. O limite inicial é de 40 simulações e 45 segundos de cálculo após a leitura do inventário. Ambos são ajustáveis. A ferramenta informa quando a busca foi parcial e conserva alternativas concluídas ao usar **Interromper busca**.

## Limites de interpretação

A classificação confirma apenas as verificações topológicas da prévia na rede GIS analisada. A recomendação depende das alternativas que o orçamento de busca permitiu verificar. A cadeia mostra uma sequência efetiva de uniões reproduzidas e pode haver outras sequências equivalentes. As decisões sobre a rede física e o teste de importação nativa continuam dependendo de revisão em campo e no WaterGEMS.
