"""Evidências geométricas de associação, sem alterar o grafo ou as decisões."""

from collections import Counter, defaultdict
from math import isfinite

from qgis.core import QgsFeature, QgsSpatialIndex

from auditoria_fronteiras.entradas import crs_processamento, digest
from auditoria_fronteiras.modelos import Parametros, verificar_cancelamento
from .investigacao_gis import geometria
from .tipos_modelbuilder import DIRECIONAIS
from .validacao_modelbuilder_gis import EPS, linha


TIPO = 'MODELBUILDER_SUGESTOES_EQUIP'
RAIO_PADRAO = 2.0
INTERMEDIARIOS = (*DIRECIONAIS, 'HYDRANT', 'AIR_VALVE')
ATIVOS = ('CONFIRMADA', 'ALTERADA_MANUALMENTE')
SEM_ASSOCIACAO = ('ASSOCIACAO_REJEITADA', 'PENDENTE')
INVALIDADA = 'INVALIDADA_POR_ALTERACAO_DA_FONTE'


def validar_raios(raios):
    if not isinstance(raios, dict) or any(
            not isinstance(r, (int, float)) or isinstance(r, bool) or not isfinite(r) or r < EPS
            for r in raios.values()):
        raise ValueError('Informe raios de busca positivos em metros.')


def validar_revisao(dados, projeto):
    if (dados.get('projeto_uid') != projeto or not dados.get('escopo') or not dados.get('execucao')
            or not isinstance(dados.get('itens'), dict)):
        raise ValueError('Confira o projeto e a execução das sugestões.')
    validar_raios(dados.get('raios'))


def _chave(e):
    if e.get('origem') and e.get('id') not in (None, ''):
        valor = e['id']
        return digest([e.get('categoria_gis', e['categoria']), e['origem'], type(valor).__name__, valor])
    return None


def chaves_unicas(equipamentos):
    """Usadas somente para alertar sobre mudança, nunca para reassociar por ID GIS."""
    chaves = {e['uid']: _chave(e) for e in equipamentos}
    contagens = Counter(chaves.values())
    return {uid: chave for uid, chave in chaves.items() if chave and contagens[chave] == 1}


def decisoes_por_equipamento(equipamentos, itens):
    chaves = chaves_unicas(equipamentos)
    uids = {e['uid'] for e in equipamentos}
    antigas = defaultdict(list)
    for uid, r in itens.items():
        if uid not in uids and r.get('referencia_fonte'):
            antigas[r['referencia_fonte']].append(r)
    return {u: itens[u] if u in itens else dict(antigas[chaves[u]][0], estado=INVALIDADA)
            for u in uids if u in itens or (u in chaves and len(antigas[chaves[u]]) == 1)}


def assinatura_geometria(e):
    return digest(e.get('wkb_original') or e.get('wkb'))


def assinatura_pipe(p):
    wkb = p.get('wkb')
    return digest(wkb.hex() if isinstance(wkb, bytes) else wkb)


def assinatura_busca(previa):
    m = previa['manifesto']
    return digest([m['execucao'], m.get('assinatura_topologia_exportavel'),
                   sorted((e['uid'], assinatura_geometria(e)) for e in previa['equipamentos'])])


def _projecao(p, g, ponto, raio):
    comprimento = g.length()
    medida = g.lineLocatePoint(ponto)
    if not 0 <= medida <= comprimento:
        return None
    local = g.interpolate(medida)
    distancia = ponto.distance(local)
    if not 0 <= distancia <= raio:
        return None
    no = None
    if medida <= EPS:
        medida, no = 0., p['no_a']
    elif comprimento - medida <= EPS:
        medida, no = comprimento, p['no_b']
    xy = g.interpolate(medida).asPoint()
    return dict(segmento=p['uid'], parte=p['parte'], pipe_original=p['original'], no=no,
                fracao=medida / comprimento, distancia_m=distancia, xy=[xy.x(), xy.y()],
                simples=g.isSimple() and p['no_a'] != p['no_b'])


def analisar(previa, raios, confirmadas, cancelar=None):
    """Busca por índice espacial na fotografia métrica. Âncoras próximas nunca são unidas."""
    from .gestao_modelagem import posicionar

    validar_raios(raios)
    m = previa['manifesto']
    crs_processamento(Parametros(crs=m['crs']))
    indice, tubos, incidentes = QgsSpatialIndex(), {}, defaultdict(set)
    for i, p in enumerate(previa['pipes']):
        verificar_cancelamento(cancelar)
        g = linha(p)
        if g is None or g.length() <= EPS:
            continue
        feat = QgsFeature(i)
        feat.setGeometry(g)
        indice.addFeature(feat)
        tubos[i] = (p, g)
        for no in (p['no_a'], p['no_b']):
            if no:
                incidentes[no].add(p['uid'])

    equipamentos = previa['equipamentos']
    indice_equipamentos = QgsSpatialIndex()
    pontos_equipamentos = {}
    if any(e['categoria']=='BOOSTER' for e in equipamentos):
        for i,e in enumerate(equipamentos):
            verificar_cancelamento(cancelar)
            g = geometria(e.get('wkb'))
            if e['categoria']=='BOOSTER' or g is None or g.type()!=0 or g.isMultipart():
                continue
            f = QgsFeature(i)
            f.setGeometry(g)
            indice_equipamentos.addFeature(f)
            pontos_equipamentos[i] = g
    chaves = chaves_unicas(equipamentos)
    decisoes = decisoes_por_equipamento(equipamentos, confirmadas)
    portas = {tuple(p): n['uid'] for n in previa['nos'] for p in n.get('portas', ())}
    origens = defaultdict(list)
    for r in previa.get('operacoes', ()):
        if r['tipo'] == 'ORIGEM' and r.get('equipamento'):
            origens[r['equipamento']].append(r)
    por_segmento = {p['uid']: p for p, _ in tubos.values()}
    itens, ocupacao = {}, defaultdict(list)
    for e in equipamentos:
        verificar_cancelamento(cancelar)
        u, tipo = e['uid'], e['categoria']
        raio = raios.get(tipo, raios.get('*', RAIO_PADRAO))
        r = itens[u] = dict(equipamento=u, categoria=tipo, raio_m=raio, estado='PENDENTE',
                            execucao=m['execucao'], confianca='INDETERMINADA', candidatos=[],
                            assinatura_equipamento=assinatura_geometria(e))
        declaracoes = [*e.get('declaracoes', ()), *origens[u]]
        for d in declaracoes:
            for porta in d.get('portas', ()):
                if no := portas.get(tuple(porta)):
                    ocupacao['NO', no].append((0., u))
        if u in decisoes or declaracoes:
            d = decisoes.get(u, {})
            r.update(motivo='A decisão ou o vínculo cadastrado tem prioridade.',
                     estado=d.get('estado', 'CONFIRMADA'))
            if r['estado'] in ATIVOS and (p := por_segmento.get(d.get('segmento'))):
                fracao = (d['fracao'] - p['inicio']) / (p['fim'] - p['inicio'])
                no = p['no_a'] if fracao == 0. else p['no_b'] if fracao == 1. else None
                chave = ('NO', no) if no else ('PARTE', p['parte'])
                if d.get('hidraulico') not in ('REGISTRO', 'BOOSTER', 'INVENTARIO'):
                    ocupacao[chave].append((d['fracao'], u))
            continue
        ponto = geometria(e.get('wkb'))
        if ponto is None or ponto.type() != 0 or ponto.isMultipart():
            r['motivo'] = 'A busca requer uma geometria pontual única.'
            continue
        xy = ponto.asPoint()
        r['xy_original'] = [xy.x(), xy.y()]
        caixa = ponto.boundingBox()
        caixa.grow(raio)
        if tipo=='BOOSTER':
            proximos = []
            for i in indice_equipamentos.intersects(caixa):
                verificar_cancelamento(cancelar)
                d = ponto.distance(pontos_equipamentos[i])
                if 0<=d<=raio:
                    proximos.append(dict(uid=equipamentos[i]['uid'],categoria=equipamentos[i]['categoria'],distancia_m=d))
            r['equipamentos_proximos'] = sorted(proximos,key=lambda q:(q['distancia_m'],q['uid']))
        candidatos = []
        for i in indice.intersects(caixa):
            verificar_cancelamento(cancelar)
            p, g = tubos[i]
            if c := _projecao(p, g, ponto, raio):
                candidatos.append(c)
        candidatos.sort(key=lambda c: (c['distancia_m'], c['segmento']))
        r['candidatos'] = candidatos
        if not candidatos:
            r['motivo'] = 'Nenhuma tubulação foi localizada no raio configurado.'
            continue
        exatos = [c for c in candidatos if c['distancia_m'] <= EPS]
        relevantes = exatos or candidatos
        # Registro se associa a um Pipe específico, mesmo quando várias pontas compartilham um nó.
        alvos = {('NO', c['no']) if c['no'] and tipo != 'REGISTRO' else ('SEG', c['segmento'])
                 for c in relevantes}
        r.update(estado='SUGERIDA', tipo='AMBIGUA', confianca='BAIXA')
        if len(alvos) != 1 or not all(c['simples'] for c in relevantes):
            r['motivo'] = 'Há posições concorrentes ou uma linha ambígua. Escolha a associação no mapa.'
            continue
        c = relevantes[0]
        p = por_segmento[c['segmento']]
        n = len(incidentes[c['no']])
        r['incidentes'] = sorted(incidentes[c['no']])
        local = 'NO_COMUM' if n > 1 else 'TERMINAL' if c['no'] else 'INTERIOR'
        d = posicionar(previa, e, p, posicao=c['fracao'])
        r.update(tipo=local if exatos else 'PROJECAO', posicao=local, no=c['no'],
                 confianca='ALTA' if exatos else 'MODERADA',
                 plano=dict(d, hidraulico=tipo, referencia_fonte=chaves.get(u)))
        if tipo in (*DIRECIONAIS, 'BOOSTER'):
            r['motivo'] = ('Escolha entrada e saída. A geometria identifica os lados, mas não informa a orientação.'
                           if n == 2 or not c['no'] else
                           'Confira as tubulações incidentes. A posição não identifica dois lados inequívocos.')
        elif tipo in ('RESERVOIR', 'TANK') and not c['no']:
            r['motivo'] = 'A projeção no interior requer uma ligação explicitamente definida.'
        elif tipo == 'AIR_VALVE' and c['no'] and n != 2:
            r['motivo'] = 'O ponto pode ser associado, mas a representação em série precisa de dois trechos incidentes.'
        else:
            r['motivo'] = ('Coincidência com nó existente.' if c['no'] and exatos else
                           'Projeção única no trecho. Confira o ponto adotado no mapa.')
            r['lote'] = bool(exatos and tipo in ('RESERVOIR', 'TANK', 'HYDRANT', 'AIR_VALVE', 'REGISTRO'))
        if p.get('participacao') == 'NAO_INCLUIDO':
            r.update(lote=False, motivo=r['motivo']+' A tubulação está fora da execução de conectividade.')
        if tipo not in ('BOOSTER', 'REGISTRO', 'DISPOSITIVO', 'ENTRADA'):
            chave = ('NO', c['no']) if c['no'] else ('PARTE', p['parte'])
            ocupacao[chave].append((0. if c['no'] else d['fracao'], u))

    for alvos in ocupacao.values():
        alvos = sorted(set(alvos))
        for (fa, a), (fb, b) in zip(alvos, alvos[1:]):
            if a != b and fb - fa <= 1e-12:
                for u in (a, b):
                    r = itens[u]
                    if r.get('plano'):
                        r.update(lote=False, confianca='BAIXA',
                                 motivo='Mais de um equipamento aponta para a mesma posição nodal. Revise no mapa.')
    return itens
