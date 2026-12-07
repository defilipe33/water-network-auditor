"""Planejamento de marcações e leitura da evidência da execução GIS."""

ROTULOS = {
    'APLICADA': 'Aplicada',
    'SEPARADA': 'Sem conexão respeitada',
    'FORA': 'Fora da hipótese',
    'REFERENCIA_ALTERADA': 'Referência alterada',
    'INCOMPATIVEL': 'Incompatível',
    'PENDENTE': 'Pendente de revisão',
    'NAO_ENCONTRADA': 'Não encontrada na execução',
    'REVISAO_ANTERIOR': 'Outra revisão na execução',
    'SEM_EXECUCAO': 'Sem execução aberta',
}


def planejar_marcacao(linhas, acao):
    """Cada linha contém a relação elegível e sua marca atual."""
    alteracoes = {}
    for r, marcada in linhas:
        if acao == 'INVERTER':
            incluir = not marcada
        else:
            incluir = (acao == 'MARCAR' or acao == 'CONFIRMADAS' and r.get('decisao') == 'CONFIRMADA'
                       or acao == 'VERIFICADAS' and r.get('acompanhamento') == 'VERIFICADO')
        if incluir != marcada:
            alteracoes[r['uuid']] = marcada, incluir
    return alteracoes


class ConferenciaConexoes:
    def __init__(self, execucao):
        self.execucao = execucao
        self.participantes = {r['uuid']: r for r in (execucao or {}).get('participantes', ())}
        self.resolucoes = (execucao or {}).get('resolucoes_conexoes', {})
        self._portas = None
        self._componentes = None

    def nos(self, r):
        if self._portas is None:
            self._portas = {tuple(p): n['uid'] for n in self.execucao.get('nos', ()) for p in n['portas']}
        return [self._portas.get(tuple(p)) for p in r.get('portas', ())]

    def componentes(self, r):
        if self._componentes is None:
            self._componentes = {u: c['uid'] for c in self.execucao.get('componentes', ()) for u in c['tubos']}
        return sorted({self._componentes[u] for u, _ in r['portas'] if u in self._componentes})

    def _estado_calculado(self, r):
        uid = r['uuid']
        if r['tipo'] == 'PIPE':
            if uid in self.execucao.get('propostas_aplicadas', ()):
                return 'APLICADA'
            return 'INCOMPATIVEL'
        estado = self.resolucoes.get(uid)
        if estado == 'SEPARADA':
            nos = [n for n in self.nos(r) if n is not None]
            if len(nos) != len(set(nos)):
                return 'INCOMPATIVEL'
        if estado in ('CANDIDATA', 'INDETERMINADA'):
            return 'PENDENTE'
        return estado if estado in ROTULOS else 'NAO_ENCONTRADA'

    def estado(self, r):
        if not self.execucao:
            return 'SEM_EXECUCAO', None
        calculada = self.participantes.get(r['uuid'])
        if not calculada:
            # As fotografias antigas sem inventário de participantes não provam uma exclusão.
            fixa = (self.execucao.get('hipotese') or {}).get('vinculos', {})
            return ('FORA' if 'participantes' in self.execucao and r['uuid'] not in fixa
                    else 'NAO_ENCONTRADA'), None
        atual = self._estado_calculado(calculada)
        return ('REVISAO_ANTERIOR' if r['rev'] != calculada['rev'] else atual), atual
