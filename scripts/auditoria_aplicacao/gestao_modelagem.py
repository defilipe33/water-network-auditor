"""Decisões complementares de modelagem, por identidade e revisão de hipótese."""

from collections import defaultdict
from copy import deepcopy
from math import dist, isfinite

from qgis.core import QgsGeometry, QgsPointXY

from auditoria_fronteiras.entradas import digest
from . import conjuntos_modelagem as conjuntos
from .investigacao_gis import geometria
from .tipos_modelbuilder import CAMADAS, DIRECIONAIS
from .validacao_modelbuilder_gis import EPS, linha


USO='MODELBUILDER_USO_PIPES'
EQUIPAMENTOS='MODELBUILDER_ASSOC_EQUIP'
FUNCOES=('A_DEFINIR','DISTRIBUICAO','ADUCAO','RECALQUE','OUTRA')
ATIVIDADES=('A_DEFINIR','ATIVO','INATIVO')
PARTICIPACAO=('MANTER','INCLUIR','EXCLUIR')
TIPOS_EQ=(*[k for k in CAMADAS if k!='JUNCTION'],'BOOSTER','INVENTARIO')


def escopo(m):
    return (m.get('hipotese') or {}).get('uuid') or m['execucao']


def identidade(projeto,contexto,tipo):
    return digest([projeto,contexto,tipo])


def validar(d,projeto,tipo):
    if d.get('projeto_uid')!=projeto or not d.get('escopo') or not isinstance(d.get('itens'),dict):
        raise ValueError('Confira o projeto e o contexto das decisões de modelagem.')
    for u,r in d['itens'].items():
        if not isinstance(u,str) or not u or not isinstance(r,dict):
            raise ValueError('Uma decisão perdeu a identidade WNA.')
        if tipo==USO:
            if (not r.get('original') or r.get('funcao') not in FUNCOES
                    or r.get('atividade') not in ATIVIDADES or r.get('participacao') not in PARTICIPACAO):
                raise ValueError('Especifique função, atividade e participação em campos separados.')
            if r.get('intervalo') is not None:
                a,b=r['intervalo']
                if not r.get('parte') or not 0<=a<b<=1 or r['participacao']!='MANTER':
                    raise ValueError('A exceção por segmento só pode definir função e atividade.')
        else:
            f=r.get('fracao')
            if (r.get('hidraulico') not in TIPOS_EQ or r.get('equipamento')!=u or not r.get('parte')
                    or not isinstance(f,(int,float)) or not 0<=f<=1 or not r.get('crs')):
                raise ValueError('A associação precisa da identidade, tipo, posição, Pipe e CRS.')
            for k in ('xy_original','xy_adotada'):
                if len(r.get(k,()))!=2 or not all(isfinite(x) for x in r[k]):
                    raise ValueError('Coordenadas da associação inválidas.')


def consultar(m,historico):
    """Lê decisões por hipótese. Uma coleção vazia explícita suspende a herança."""
    revisoes={(r['uuid'],r['rev']):r for r in historico if r['tipo']=='HIPOTESE'}
    atuais={(r.get('escopo'),r['tipo']):r for r in historico if r['tipo'] in (USO,EQUIPAMENTOS)}
    contextos=[escopo(m)]
    h=m.get('hipotese') or {}
    while (ant:=h.get('hipotese_origem')) and ant['uuid'] not in contextos:
        contextos.append(ant['uuid'])
        h=revisoes.get((ant['uuid'],ant['rev']),{})
    return {t:next((atuais[(u,t)] for u in contextos if (u,t) in atuais),{}) for t in (USO,EQUIPAMENTOS)}


def classificar(previa,revisao):
    itens=revisao.get('itens',{})
    intervalos=defaultdict(list)
    for r in itens.values():
        if r.get('intervalo'):intervalos[r['parte']].append(r)
    saida=[]
    for p in previa['pipes']:
        r=itens.get(p['original'])
        candidatas=[v for v in intervalos[p['parte']] if
                    v['intervalo'][0]<=p['inicio'] and p['fim']<=v['intervalo'][1]]
        if candidatas:
            r=min(candidatas,key=lambda v:(v['intervalo'][1]-v['intervalo'][0],v['intervalo']))
        saida.append(dict(p,funcao=r['funcao'],atividade=r['atividade'],uso_pipe_rev=revisao['rev'],
                          participacao_pretendida=r['participacao'],justificativa_uso=r.get('nota','')) if r else dict(p))
    return dict(previa,pipes=saida)


def hipoteses_de_uso(h,previa,itens):
    if not h or not h.get('rev') or not h.get('assinatura_inventario'):
        raise ValueError('Salve e execute uma hipótese antes de alterar a participação.')
    anteriores=set(h['configuracao']['parametros'].get('pipes_excluidos',()))
    rede={f['uid'] for f in h['configuracao']['fontes'] if f['categoria']=='PIPE'}
    conhecidos={p['original'] for p in previa['pipes'] if rede.intersection(p.get('fontes',()))
                and not p.get('proposta')}
    alvo=set(anteriores)
    for r in itens.values():
        if r['participacao']=='MANTER':continue
        u=r['original']
        if u not in conhecidos:
            raise ValueError('A participação só pode ser ajustada para um Pipe cadastrado nas fontes da hipótese.')
        if r['participacao']=='EXCLUIR':alvo.add(u)
        else:alvo.discard(u)
    if alvo==anteriores:raise ValueError('As decisões não alteram a participação desta hipótese.')
    d=deepcopy(h)
    prm=d['configuracao']['parametros']
    if alvo:prm['pipes_excluidos']=sorted(alvo)
    else:prm.pop('pipes_excluidos',None)
    return dict(d,nome=h['nome']+' · participação dos Pipes',
                hipotese_origem={k:h[k] for k in ('uuid','rev')})


def selecoes_de_uso(previa):
    grupos=defaultdict(set)
    for p in previa['pipes']:
        if not p.get('uso_pipe_rev'):continue
        for k in ('atividade','funcao'):
            grupos[k,p[k]].add(('PIPE',p['uid']))
    m=previa['manifesto']
    for (criterio,valor),chaves in sorted(grupos.items()):
        uid=digest(['classificacao-pipes',m['projeto'],m['execucao'],criterio,valor])
        d=conjuntos.compor(previa,chaves,nome=f'{criterio.capitalize()} · {valor.replace("_"," ")}',categoria='ATIVIDADE',
            subpasta='Classificação dos Pipes',criterio={'campo':criterio,'valor':valor},origem='AUTOMATICA')
        yield dict(d,uuid=uid,rev=digest([uid,sorted(chaves)]))


def nome(r):
    return str(r.get('label') or r.get('gis_id') or r.get('id') or r['uid'])


def posicionar(previa,e,p,*,posicao=None):
    g=linha(p)
    original=geometria(e.get('wkb_original') or e.get('wkb'))
    if not g or g.length()<=EPS or not original or original.type()!=0 or original.isMultipart():
        raise ValueError('Selecione um equipamento pontual e um Pipe com geometria linear.')
    # posicao é uma fração no segmento selecionado, em coordenadas métricas da prévia.
    f=g.lineLocatePoint(original)/g.length() if posicao is None else posicao
    if not 0<=f<=1:raise ValueError('A posição não identifica o segmento selecionado.')
    xy=g.interpolate(f*g.length()).asPoint()
    po=original.asPoint()
    b=previa['manifesto']
    return dict(equipamento=e['uid'],original_equipamento=e.get('feicao'),id_gis=e.get('id'),
                categoria_gis=e.get('categoria_gis',e['categoria']),parte=p['parte'],pipe_original=p['original'],
                segmento=p['uid'],fracao=round(p['inicio']+(p['fim']-p['inicio'])*f,12),
                xy_original=[po.x(),po.y()],xy_adotada=[xy.x(),xy.y()],deslocamento_m=po.distance(xy),crs=b['crs'])


def aplicar_associacoes(previa,revisao):
    itens=revisao.get('itens',{})
    por_parte=defaultdict(list)
    for p in previa['pipes']:por_parte[p['parte']].append(p)
    equipamentos=[]
    for e in previa['equipamentos']:
        a=itens.get(e['uid'])
        if a is None:
            equipamentos.append(e)
            continue
        a=dict(a,rev=revisao['rev'])
        orig=e.get('wkb_original') or e.get('wkb')
        r=dict(e,wkb_original=orig,categoria_gis=e.get('categoria_gis',e['categoria']),
               categoria=a['hidraulico'],associacao_modelagem=a,declaracoes=[])
        pos=a['fracao']
        x,y=a['xy_adotada']
        ponto=QgsGeometry.fromPointXY(QgsPointXY(x,y))
        segmentos=[]
        pontas=set()
        if a['crs']==previa['manifesto']['crs']:
            for p in por_parte[a['parte']]:
                inicio,fim=p['inicio'],p['fim']
                if p.get('original')!=a['pipe_original'] or not inicio-1e-12<=pos<=fim+1e-12 or fim<=inicio:
                    continue
                g=linha(p)
                if not g:continue
                comprimento=g.length()
                f=max(0.,min(1.,(pos-inicio)/(fim-inicio)))
                esperado=g.interpolate(f*comprimento)
                precisao=max(EPS,comprimento/(fim-inicio)*1e-12)
                if esperado.isEmpty() or not 0<=esperado.distance(ponto)<=precisao:
                    continue
                segmentos.append(p)
                for fracao,distancia in ((inicio,f*comprimento),(fim,(1-f)*comprimento)):
                    if distancia<=precisao:pontas.add(fracao)
        if not segmentos or len(pontas)>1:
            r['associacao_invalida']='A referência da associação mudou. Confira a posição e o Pipe.'
        else:
            r['wkb']=bytes(ponto.asWkb()).hex()
            # A mesma porta pode ocorrer em dois segmentos derivados do mesmo Pipe.
            portas=[[a['parte'],f] for f in pontas]
            r['declaracoes']=[dict(uuid=digest(['associacao-modelagem',e['uid']]),portas=portas,
                tubos_uid=[a['parte']],posicao='NO_ADOTADO' if portas else 'INTERMEDIARIA')]
        equipamentos.append(r)
    return dict(previa,equipamentos=equipamentos)


def atributos_vinculados(r,valores):
    a=r.get('associacao_modelagem')
    if not a or r.get('associacao_invalida'):return valores
    t=r['categoria']
    if t in DIRECIONAIS and a.get('montante') and a.get('jusante'):
        return dict(valores,mb_mont=a['montante'],mb_jus=a['jusante'])
    return valores
