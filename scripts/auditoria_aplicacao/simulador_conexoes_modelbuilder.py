"""Compara hipóteses transitórias com a fotografia de referência da rede GIS."""

from collections import Counter, defaultdict, deque
from itertools import combinations
from math import isfinite
from time import monotonic

from auditoria_fronteiras.entradas import digest
from auditoria_fronteiras.modelos import Cancelado, verificar_cancelamento
from . import resolver_conexoes_modelbuilder as resolver
from .topologia_derivada import preparar as materializar
from .validacao_modelbuilder_gis import diagnosticar


VALIDA='Topologicamente válida na prévia'
INCONSISTENTE='Permanece inconsistente'
INDETERMINADA='Indeterminada — exige revisão adicional'
INTERROMPIDA='Não simulada ou interrompida'
UNIOES={
    'JUNCTION_CADASTRADA':'Junction cadastrada',
    'EXTREMIDADES_COINCIDENTES':'Extremidades coincidentes',
    'INFERENCIA_EXTREMIDADES':'Inferência de extremidades',
    'DIVISAO_COINCIDENTE':'Posições equivalentes na mesma linha',
    'RELACAO_EXPLICITA':'Relação explícita',
    'VINCULO_COMPLEMENTAR':'Vínculo de tubulação complementar',
}


def cadeia(unioes,pipe):
    """Encontra o caminho entre as duas portas na árvore de uniões efetivas."""
    inicio=(pipe['parte'],pipe['inicio'])
    fim=(pipe['parte'],pipe['fim'])
    adj=defaultdict(list)
    for a,b,tipo,referencia in unioes:
        adj[a].append((b,tipo,referencia))
        adj[b].append((a,tipo,referencia))
    vistos={inicio:None}
    fila=deque([inicio])
    while fila and fim not in vistos:
        a=fila.popleft()
        for b,tipo,ref in adj[a]:
            if b not in vistos:
                vistos[b]=(a,b,tipo,ref)
                fila.append(b)
    passos=[]
    while e:=vistos.get(fim):
        passos.append(e)
        fim=e[0]
    return list(reversed(passos))


def motivos_protecao(x):
    r=x['registro']
    motivos=[]
    if x['referencia_incompativel']:motivos.append('Referência geométrica alterada')
    if r['rev']!=x['ultima_revisao']:motivos.append('Revisão divergente' if x['ultima_revisao'] else 'Revisão vigente indisponível')
    if not r.get('habilitado',True) or x.get('indisponivel'):
        motivos.append('Relação desabilitada ou indisponível')
    if r.get('decisao')=='SEPARADA':
        motivos.append('Separação registrada')
    elif r.get('decisao')!='CONFIRMADA':
        motivos.append('Veredito incompatível com inclusão automática')
    if not motivos and x['situacao'] not in ('APLICADA','FORA_DA_HIPOTESE'):
        motivos.append('Relação sem aplicação na fotografia')
    return motivos


def _especificacao(nome,escolhas,*,consolidar=None,edicoes=None,parametros=None,separacao=None,local=False):
    return dict(nome=nome,escolhas=escolhas,consolidar=consolidar,edicoes=edicoes or {},parametros=parametros,
                separacao=separacao,local=local)


def _reposicionamentos(foto,analise,ligacoes):
    por_partes=defaultdict(list)
    for d in foto.get('diagnosticos',()):
        if d['tipo'] in ('CONEXAO_T','EXTREMIDADES_PROXIMAS') and len(d.get('portas',()))==2:
            por_partes[tuple(sorted(u for u,_ in d['portas']))].append(d)
    for x in ligacoes:
        r=x['registro']
        if len(r['portas'])!=2 or r.get('dirigida') or r.get('direcao'):
            continue
        antigas=dict(r['portas'])
        candidatas=[]
        for d in por_partes[tuple(sorted(antigas))]:
            deslocamentos=[abs(f-antigas[u])*analise['tubos'][u]['comprimento_m'] for u,f in d['portas']]
            if 0<max(deslocamentos)<=analise['tolerancia']:
                candidatas.append((sum(deslocamentos),d['uid'],d['portas']))
        if candidatas:
            yield x,min(candidatas)[2]


def _alternativas(foto,analise,ligacoes):
    ids=[x['registro']['uuid'] for x in ligacoes]
    letras={x['registro']['uuid']:x['letra'] for x in analise['ligacoes']}
    base=dict.fromkeys(letras,resolver.PRESERVAR)
    yield _especificacao('Manter configuração atual',base)
    if not ids:
        return
    atual={x['registro']['uuid'] for x in ligacoes if x['situacao']=='APLICADA'}
    for grupo in (ids,[]):
        escolhas={**base,**{u:resolver.MANTER if u in grupo else resolver.EXCLUIR for u in ids}}
        yield _especificacao('Manter todas as elegíveis' if grupo else 'Deixar fora todas as elegíveis',escolhas)
    for u in reversed(ids):
        if u in atual and len(atual)>2:
            yield _especificacao(f'Deixar fora {letras[u]}',dict(base,**{u:resolver.EXCLUIR}))
    for u in ids:
        yield _especificacao(f'Manter somente {letras[u]}',
            {**base,**{v:resolver.MANTER if v==u else resolver.EXCLUIR for v in ids}})

    # A posição de um nó comum precisa ser explicitamente escolhida, inclusive na prévia.
    grupos=[]
    for d in analise['duplicatas']:
        if d['tipo'] in ('EXATA','PROVAVEL'):
            par=tuple(sorted(r['uuid'] for r in d['registros']))
            if set(par)<=set(ids):
                grupos.append(par)
    if len(atual)>1:
        grupos.append(tuple(sorted(atual)))
    for grupo in dict.fromkeys(grupos):
        principais=grupo if len(ids)<=5 else grupo[:1]
        for u in principais:
            yield _especificacao(f"Testar nó comum {' + '.join(letras[v] for v in grupo)} em {letras[u]}",
                                 {**base,**dict.fromkeys(grupo,resolver.MANTER)},consolidar=u)
    for x,portas in _reposicionamentos(foto,analise,ligacoes):
        u=x['registro']['uuid']
        yield _especificacao(f"Reposicionar {x['letra']} na candidata geométrica",
                             dict(base,**{u:resolver.MANTER}),edicoes={u:portas})
    if len(ids)<=5:
        for n in range(2,len(ids)):
            for grupo in combinations(ids,n):
                mantidas=set(grupo)
                yield _especificacao('Manter '+', '.join(letras[u] for u in grupo),
                    {**base,**{u:resolver.MANTER if u in mantidas else resolver.EXCLUIR for u in ids}})
    else:
        for a,b in zip(ids,ids[1:]):
            yield _especificacao(f'Manter {letras[a]} e {letras[b]}',
                {**base,**{u:resolver.MANTER if u in (a,b) else resolver.EXCLUIR for u in ids}})


def _arestas(foto):
    return {(e['tubo'],e['inicio'],e['fim']):(e['a'],e['b']) for e in foto['arestas']}


def _problemas(foto,tolerancia,cancelar,correcoes=None,segmentar=False):
    pipes,nos,_,_=materializar(foto,cancelar,tolerar_pontas=True)
    previa=dict(operacoes=[],manifesto={})
    _,_,pendencias,_,_=diagnosticar(previa,pipes,nos,tolerancia,cancelar=cancelar,
                                  correcoes=correcoes,segmentar=segmentar)
    return {(r['codigo'],r.get('parte') or r['uid'],r.get('inicio'),r.get('fim')):r
            for r in pendencias if r['gravidade']!='INFORMACAO'}


def _componentes(foto):
    comp={g['uid']:frozenset(g['origens']) for g in foto['componentes']}
    return {u:g['uid'] for g in foto['componentes'] for u in g['tubos']},comp


def _mudancas(antes,depois,cancelar):
    a,b=_arestas(antes),_arestas(depois)
    criadas=b.keys()-a.keys()
    removidas=a.keys()-b.keys()
    partes={k[0] for k in a.keys()|b.keys() if a.get(k)!=b.get(k)}
    comp_a,orig_a=_componentes(antes)
    comp_b,orig_b=_componentes(depois)
    para_a,para_b=defaultdict(set),defaultdict(set)
    perdas,ganhos,sem_origem=set(),set(),set()
    origens_perdidas,origens_ganhas=Counter(),Counter()
    tubos={t['uid']:t for t in antes['tubos']}
    for u in comp_a.keys() & comp_b.keys():
        verificar_cancelamento(cancelar)
        x,y=comp_a[u],comp_b[u]
        para_a[x].add(y)
        para_b[y].add(x)
        if ausentes:=orig_a[x]-orig_b[y]:
            perdas.add(u)
            origens_perdidas.update(ausentes)
            if not orig_b[y]:sem_origem.add(u)
        if adicionais:=orig_b[y]-orig_a[x]:
            ganhos.add(u)
            origens_ganhas.update(adicionais)
    return dict(partes=partes,pipes=len({tubos.get(u,{}).get('feicao') or u for u in partes}),
                segmentos_criados=len(criadas),segmentos_removidos=len(removidas),
                separados=sum(len(v)>1 for v in para_a.values()),unidos=sum(len(v)>1 for v in para_b.values()),
                perdeu_origens=sorted(perdas),ganhou_origens=sorted(ganhos),perdeu_todas_origens=sorted(sem_origem),
                origens_perdidas=dict(origens_perdidas),origens_ganhas=dict(origens_ganhas),perda_m=sum(
                    tubos[u]['comprimento_m'] for u in perdas),origens_alteradas=sorted(
                    set(antes['origens_validas'])^set(depois['origens_validas'])))


def referencia(foto,tolerancia,cancelar,*,correcoes=None,segmentar=False):
    return _problemas(foto,tolerancia,cancelar,correcoes=correcoes,segmentar=segmentar)


def avaliar(foto,depois,analise,pipe,plano,conjuntos,base,tolerancia,cancelar=None,*,segmentar=False,correcoes=None):
    problemas=_problemas(depois,tolerancia,cancelar,correcoes=correcoes,segmentar=segmentar)
    criticas={k:r for k,r in problemas.items() if r['gravidade']=='CRITICA'}
    novas=[r for k,r in criticas.items() if k not in base or base[k]['gravidade']!='CRITICA']
    avisos=[r for k,r in problemas.items() if k not in base and r['gravidade']=='AVISO']
    no_trecho=[r for r in criticas.values() if r.get('parte')==pipe['parte']]
    medidas=_mudancas(foto,depois,cancelar)
    impacto=resolver.impacto(foto,depois,analise,conjuntos,plano,partes_globais=medidas['partes'])
    verificadas=[x['registro']['uuid'] for x in analise['ligacoes']
                 if x['registro'].get('acompanhamento')=='VERIFICADO' and x['registro']['uuid'] in plano['operacoes']]
    incompativeis=[u for u,d in plano['escolhas'].items() if d==resolver.MANTER
                   and depois['resolucoes_conexoes'].get(u)!='APLICADA']
    antes_resolvidas={u for u,v in foto['resolucoes_conexoes'].items() if v=='APLICADA'}
    incompativeis=sorted(set(incompativeis)|{u for u in antes_resolvidas-plano['operacoes'].keys()
                     if depois['resolucoes_conexoes'].get(u)!='APLICADA'})
    partes_presentes={t['tubo'] for t in depois['arestas']}
    estado=(INCONSISTENTE if no_trecho or novas else INDETERMINADA if incompativeis or
            pipe['parte'] not in partes_presentes else VALIDA)
    # A interface só precisa da geometria local e das contagens globais.
    impacto['componentes_antes']=[g['uid'] for g in impacto['componentes_antes']]
    impacto['componentes_depois']=[g['uid'] for g in impacto['componentes_depois']]
    renumeradas=sum(op['dados'] is not None for op in plano['operacoes'].values())
    criterio=(len(novas),len(verificadas),len(medidas['origens_alteradas']),medidas['perda_m'],
              medidas['separados'],medidas['unidos'],len(plano['operacoes']),renumeradas,medidas['pipes'],
              medidas['segmentos_criados']+medidas['segmentos_removidos'])
    return dict(situacao=estado,impacto=impacto,medidas=medidas,novas=novas,avisos=avisos,total_criticas=len(criticas),
                restantes=no_trecho,incompativeis=incompativeis,verificadas=verificadas,criterio=criterio)


def _diagnosticos(foto,testemunho,analise):
    parametros=foto['parametros']
    motivos={e[2] for e in testemunho}
    base={x['registro']['uuid']:resolver.PRESERVAR for x in analise['ligacoes']}
    for a,b,tipo,_ in testemunho:
        if tipo in ('INFERENCIA_EXTREMIDADES','EXTREMIDADES_COINCIDENTES'):
            yield _especificacao('Diagnóstico · testar separação de pontas do agrupamento',base,
                                 parametros=parametros,separacao=(a,b))
            break
    if parametros.get('inferir_proximas') and ('INFERENCIA_EXTREMIDADES' in motivos or not testemunho):
        yield _especificacao('Diagnóstico · desligar inferência de pontas próximas',base,
                             parametros=dict(parametros,inferir_proximas=False))
    if 'JUNCTION_CADASTRADA' in motivos:
        yield _especificacao('Diagnóstico · isolar o efeito das Junctions cadastradas',base,
                             parametros=dict(parametros,estrategia='INFERIR'))
    if parametros.get('tolerancia',0)>0 and motivos-{'RELACAO_EXPLICITA','VINCULO_COMPLEMENTAR'}:
        yield _especificacao('Diagnóstico · testar apenas coincidência métrica',base,
                             parametros=dict(parametros,tolerancia=0.))


def _localizadas(analise,passos,todas,edicoes,revisadas):
    base={x['registro']['uuid']:resolver.PRESERVAR for x in analise['ligacoes']}
    if edicoes or revisadas:
        escolhas=dict(base,**dict.fromkeys(edicoes,resolver.MANTER))
        escolhas.update(revisadas)
        yield _especificacao('Testar as revisões explícitas do editor',escolhas,edicoes=edicoes)
    grupos=defaultdict(set)
    pares={}
    for a,b,tipo,ref in (*passos,*todas):
        if tipo in ('INFERENCIA_EXTREMIDADES','EXTREMIDADES_COINCIDENTES'):
            pares.setdefault(tuple(sorted((a,b))),None)
        elif tipo=='JUNCTION_CADASTRADA':
            grupos[ref].update(p for p in (a,b) if p[0]!='J')
    for portas in grupos.values():
        for par in combinations(sorted(portas),2):
            pares.setdefault(par,None)
            if len(pares)>=12:break
        if len(pares)>=12:break
    ajustes={x['registro']['uuid']:x['letra'] for x in analise['ligacoes']
             if not motivos_protecao(x) and x['participa']}
    explicitas=list(dict.fromkeys(ref for *_,ref in (*passos,*todas) if ref in ajustes))[:4]
    for i,par in enumerate(pares,1):
        if i>12:break
        yield _especificacao(f'Exceção local de agrupamento {i}',base,separacao=par,local=True)
        for u in explicitas[:2]:
            yield _especificacao(f'Exceção local {i} com {ajustes[u]} fora da hipótese',
                                 dict(base,**{u:resolver.EXCLUIR}),separacao=par,local=True)
    for u in explicitas:
        yield _especificacao(f'Revisar união explícita · deixar {ajustes[u]} fora',dict(base,**{u:resolver.EXCLUIR}))


def buscar(foto,analise,pipe,conjuntos,executar,*,limite=40,segundos=45,tolerancia=.001,
           cancelar=None,etapa=lambda *_:None,correcoes=None,segmentar=False,investigar=False,edicoes=None,revisadas=None):
    """O executor recebe parâmetros, participantes, cancelamento e sinal para rastrear uniões."""
    if limite<1 or not isfinite(segundos) or segundos<=0:
        raise ValueError('Informe limites positivos para o simulador.')
    prazo=monotonic()+segundos
    motivo=None
    n=0
    linhas=[]
    assinaturas=set()
    testemunho=[]
    unioes_no=[]
    ancoras={}
    reproduziu=False
    def parar():
        nonlocal motivo
        if cancelar and cancelar():
            motivo='cancelamento'
        elif monotonic()>=prazo:
            motivo='limite de tempo'
        return motivo is not None

    protegidas=[dict(uuid=x['registro']['uuid'],letra=x['letra'],motivos=m,situacao=x['situacao'],
                     participa=x['participa'],detalhes=x['motivos']) for x in analise['ligacoes']
                if (m:=motivos_protecao(x))]
    bloqueadas={r['uuid'] for r in protegidas}
    ligacoes=sorted((x for x in analise['ligacoes'] if x['registro']['uuid'] not in bloqueadas),
                    key=lambda x:(x['registro'].get('acompanhamento')!='VERIFICADO',x['letra']))

    def testar(especificacoes):
        nonlocal n,motivo,reproduziu,testemunho,unioes_no,ancoras
        for alt in especificacoes:
            verificar_cancelamento(parar)
            try:
                plano=resolver.planejar(foto,analise,alt['escolhas'],edicoes=alt['edicoes'],consolidar=alt['consolidar'],
                                        separacao=alt['separacao'] if alt['local'] else None)
            except ValueError as erro:
                linhas.append(dict(alt,situacao=INDETERMINADA,mensagem=str(erro)))
                continue
            assinatura=digest([plano['operacoes'],alt['parametros'],alt['separacao'],alt['edicoes']])
            if assinatura in assinaturas:
                continue
            if n>=limite:
                motivo='limite de simulações'
                linhas.append(dict(alt,situacao=INTERROMPIDA,mensagem='Limite de simulações alcançado.'))
                break
            assinaturas.add(assinatura)
            diagnostico=alt['parametros'] is not None
            n+=1
            etapa(min(99,100*n//limite),f'Simulação {n} de até {limite} · {alt["nome"]}')
            try:
                participantes=plano['participantes']
                if diagnostico and (portas:=alt['separacao']):
                    uid=digest(['ensaio-separacao',portas])
                    participantes=[*participantes,dict(uuid=uid,rev=uid,tipo='CONEXAO',portas=portas,
                        situacao='HIPOTETICA',decisao='SEPARADA',categoria_candidata='EXTREMIDADES_PROXIMAS')]
                depois=executar(alt['parametros'] if diagnostico else foto['parametros'],
                                participantes,parar,n==1)
                if n==1:
                    reproduziu=(_arestas(foto)==_arestas(depois) and foto['resolucoes_conexoes']==depois['resolucoes_conexoes']
                                and _componentes(foto)==_componentes(depois))
                    if not reproduziu:
                        linhas.append(dict(alt,situacao=INDETERMINADA,mensagem=(
                            'A reprodução não coincide com a fotografia. Gere uma nova execução antes de propor alterações.')))
                        motivo='fotografia não reproduzida'
                        break
                    testemunho=cadeia(depois.get('unioes',()),pipe)
                    portas_no={tuple(p) for no in analise['nos'].values() for p in no['portas']}
                    unioes_no=[e for e in (*depois.get('unioes',()),*depois.get('unioes_redundantes',()))
                               if e[0] in portas_no and e[1] in portas_no]
                    ancoras={u:xy for u,xy in depois.get('ancoras_uniao',{}).items() if ('J',u) in portas_no}
                efeito=avaliar(foto,depois,analise,pipe,plano,conjuntos,problemas,tolerancia,parar,segmentar=segmentar,
                              correcoes=correcoes if not plano['operacoes'] and not diagnostico else None)
            except Cancelado:
                linhas.append(dict(alt,situacao=INTERROMPIDA,mensagem='A simulação foi interrompida.'))
                raise
            except (ValueError,RuntimeError) as erro:
                linhas.append(dict(alt,situacao=INDETERMINADA,mensagem=str(erro)))
                if n==1:
                    motivo='fotografia não reproduzida'
                    break
                continue
            mensagem=justificar(efeito,diagnostico)
            if diagnostico and efeito['situacao']==VALIDA:
                efeito['situacao']=INDETERMINADA
            linhas.append(dict(alt,**efeito,mensagem=mensagem,diagnostico=diagnostico,
                              efetivas=plano['escolhas'],operacoes=len(plano['operacoes']),
                              mantidas=sorted(u for u in plano['escolhas'] if depois['resolucoes_conexoes'].get(u)=='APLICADA'),
                              fora=sorted(u for u,d in plano['escolhas'].items() if d==resolver.EXCLUIR)))

    try:
        problemas=referencia(foto,tolerancia,parar,correcoes=correcoes,segmentar=segmentar)
        if investigar:
            testar([_especificacao('Manter configuração atual',
                {x['registro']['uuid']:resolver.PRESERVAR for x in analise['ligacoes']})])
            if not motivo:testar(_localizadas(analise,testemunho,unioes_no,edicoes or {},revisadas or {}))
        else:
            testar(_alternativas(foto,analise,ligacoes))
        if not motivo and not any(aplicavel(r) for r in linhas) and not investigar:
            testar(_diagnosticos(foto,testemunho,analise))
    except Cancelado:
        motivo=motivo or 'cancelamento'
    ordem={VALIDA:0,INCONSISTENTE:1,INDETERMINADA:2,INTERROMPIDA:3}
    linhas.sort(key=lambda r:(ordem[r['situacao']],r.get('criterio',()),r['nome']))
    cadeia_ids={ref for _,_,_,ref in testemunho}
    no_ids={ref for _,_,_,ref in unioes_no}
    for r in protegidas:
        r.update(cadeia=r['uuid'] in cadeia_ids,mesmo_no=r['uuid'] in no_ids)
    concluida=sum('medidas' in r for r in linhas)
    return dict(alternativas=linhas,simulacoes=n,concluidas=concluida,motivo=motivo,cadeia=testemunho,
                unioes_no=unioes_no,ancoras=ancoras,reproduziu=reproduziu,investigacao=investigar,
                limitada=len(ligacoes)>5 or investigar,protegidas=len(protegidas),protecao=protegidas,elegiveis=len(ligacoes),
                exaustiva=not investigar and not motivo and reproduziu and len(ligacoes)<=5
                    and not any(r['situacao']==INDETERMINADA and not r.get('diagnostico') for r in linhas))


def aplicavel(r):
    return passivel_de_revisao(r) and not r['medidas']['perdeu_todas_origens']


def passivel_de_revisao(r):
    return r['situacao']==VALIDA and bool(r.get('operacoes')) and not r.get('diagnostico')


def justificar(efeito,diagnostico=False):
    m=efeito['medidas']
    if diagnostico and efeito['situacao']==VALIDA:
        resultado='A alteração da regra elimina o conflito na simulação. Revise a regra antes de qualquer execução real.'
    elif efeito['situacao']==VALIDA:
        resultado='Resolve o trecho sem novas pendências topológicas críticas.'
    elif efeito['situacao']==INCONSISTENTE:
        resultado=f"{len(efeito['restantes'])} crítica(s) na parte investigada e {len(efeito['novas'])} nova(s) na rede."
    else:
        resultado='Há referência sem aplicação ou parte ausente. Confira as relações e a execução.'
    verif=len(efeito['verificadas'])
    alteradas=len(m['perdeu_origens'])
    if m['perdeu_todas_origens']:
        resultado+=f" {len(m['perdeu_todas_origens'])} parte(s) perderiam acesso a todas as origens cadastradas."
    return (f"{resultado} {verif} relação(ões) verificada(s) alterada(s). "
            f"{alteradas} parte(s) perderiam acesso a pelo menos uma origem. "
            f"{m['separados']} separação(ões) e {m['unidos']} união(ões) de componentes.")
