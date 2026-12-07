"""Rastreabilidade derivada das revisões persistidas e da execução selecionada."""

from collections import defaultdict

from auditoria_fronteiras.entradas import digest
from auditoria_fronteiras.modelos import verificar_cancelamento
from .procedencia_conexoes import nome_conexao, procedencia


CAMPOS = {k:k for k in ('WNA_MODIF','WNA_ORIGEM','WNA_ACAO','WNA_ESTADO','WNA_INTREV','WNA_INTHIP','WNA_REF')}
COLUNAS = ('uid','elementos','registro','acao','origem','estado','hipotese','execucao','revisao','data_utc',
           'antes','depois','justificativa','anterior','reverte')
ROTULOS = {
    'CONEXAO':'Relações e interpretações','REPOSICIONAR_CONEXAO':'Reposicionamento de ligação',
    'SEPARAR_NOS':'Separação de nós','CONSOLIDAR_NOS':'Consolidação de nós','PARTICIPACAO':'Participação na hipótese',
    'PIPE_COMPLEMENTAR':'Pipes complementares','DIVISAO_PIPE':'Divisão de Pipe','CORRIGIR_TOPOLOGIA':'Correção topológica',
    'EXCECAO_LOCAL':'Exceção local de agrupamento','ATIVIDADE_PIPE':'Atividade e função dos Pipes',
    'ASSOCIAR_EQUIPAMENTO':'Associação de equipamento','REPOSICIONAR_EQUIPAMENTO':'Posição para modelagem',
    'ORIENTAR_EQUIPAMENTO':'Orientação e vínculos','RECUSAR_ASSOCIACAO':'Equipamento sem associação',
    'MATERIALIZAR_NO':'Nó hidráulico preparado','START_STOP':'Referências de nós','OMITIR_EXPORTACAO':'Omissão do pacote',
    'INVENTARIO_PENDENTE':'Equipamento em inventário','CANDIDATA':'Sugestões automáticas',
}
APLICADAS = {'APLICADA','SEPARADA'}


def registro(foto,ref,acao,elementos,origem,estado,*,antes=None,depois=None,reverte=None,chave=None):
    uid=ref.get('uuid') or ref.get('uid')
    rev=ref.get('rev')
    h=foto.get('hipotese') or {}
    us=sorted({u for u in elementos if isinstance(u,str) and u})
    return dict(uid=digest(['intervencao-gis',uid,rev or foto.get('uuid'),acao,chave if chave is not None else us]),elementos=us,
                registro=uid,acao=acao,origem=origem,estado=estado,hipotese=h.get('uuid'),execucao=foto.get('uuid'),
                revisao=rev,data_utc=ref.get('data_utc') or foto.get('data_utc'),antes=antes,depois=depois,
                justificativa=ref.get('nota') or ref.get('justificativa'),anterior=ref.get('anterior'),reverte=reverte)


def estado_relacao(r,foto):
    aplicado=next((x for x in foto.get('participantes',()) if x['uuid']==r.get('uuid') and x.get('rev')==r.get('rev')),None)
    return _estado_relacao(r,foto.get('resolucoes_conexoes',{}).get(r.get('uuid')) if aplicado else None)


def _estado_relacao(r,resolucao):
    if r.get('excluido') or r.get('substituida_por'):return 'REVERTIDA'
    if resolucao in APLICADAS:return 'APLICADA'
    if resolucao=='REFERENCIA_ALTERADA':return 'INVALIDADA'
    return 'CONFIRMADA' if r.get('decisao') in ('CONFIRMADA','SEPARADA') else 'PENDENTE'


def campos(resumo,*,hipotese=None,origem='CADASTRO'):
    return dict(WNA_MODIF=int(bool(resumo and resumo['estado']=='APLICADA')),
                WNA_ORIGEM=resumo['origem'] if resumo else origem,WNA_ACAO=resumo['acao'] if resumo else None,
                WNA_ESTADO=resumo['estado'] if resumo else None,WNA_INTREV=resumo['revisao'] if resumo else None,
                WNA_INTHIP=resumo.get('hipotese') if resumo else hipotese,WNA_REF=resumo['uid'] if resumo else None)


def _relacao(foto,r,anterior,resolucao):
    u=r['uuid']
    afetados=[u,*[a for a,_ in r.get('portas',())],*[a for a,_ in (anterior or {}).get('portas',())]]
    chaves=('decisao','acompanhamento','portas','habilitado','excluido')
    antes={k:anterior.get(k) for k in chaves} if anterior else None
    depois={k:r.get(k) for k in chaves}
    depois.update(nome=nome_conexao(r),resolucao=resolucao)
    estado=_estado_relacao(r,resolucao)
    reverte=registro(foto,anterior,'CONEXAO',afetados,procedencia(r),estado,chave=u)['uid'] if anterior and estado=='REVERTIDA' else None
    yield registro(foto,r,'CONEXAO',afetados,procedencia(r),estado,antes=antes,depois=depois,reverte=reverte,chave=u)
    if anterior and depois['portas']!=antes['portas']:
        yield registro(foto,r,'REPOSICIONAR_CONEXAO',afetados,procedencia(r),estado,antes=antes,depois=depois)
    if resolucao=='SEPARADA':
        yield registro(foto,r,'SEPARAR_NOS',afetados,procedencia(r),'APLICADA',antes=antes,depois=depois)
    if resolucao=='APLICADA' and foto.get('unioes_por_conexao',{}).get(u,0)>0:
        yield registro(foto,r,'CONSOLIDAR_NOS',afetados,procedencia(r),'APLICADA',antes=antes,depois=depois)


def _colecao(foto,r,ant):
    antigos=(ant or {}).get('itens',{})
    atuais=r.get('itens',{})
    for u in sorted(antigos.keys()|atuais.keys()):
        a,b=antigos.get(u),atuais.get(u)
        if a==b:continue
        d=b or a
        eq=r['tipo']=='MODELBUILDER_ASSOC_EQUIP'
        if not eq:acao='ATIVIDADE_PIPE'
        elif d.get('estado')=='ASSOCIACAO_REJEITADA':acao='RECUSAR_ASSOCIACAO'
        else:acao='ASSOCIAR_EQUIPAMENTO'
        estado='REVERTIDA' if b is None else 'PENDENTE' if b.get('estado')=='PENDENTE' else 'CONFIRMADA'
        elementos=[u,d.get('original'),d.get('parte'),d.get('pipe_original'),d.get('segmento')]
        reverte=registro(foto,ant,acao,elementos,'USUARIO',estado)['uid'] if ant and b is None else None
        yield registro(foto,r,acao,elementos,'USUARIO',estado,antes=a,depois=b,reverte=reverte)
        if not eq or not b:continue
        if b.get('deslocamento_m',0) or a and a.get('xy_adotada')!=b.get('xy_adotada'):
            yield registro(foto,r,'REPOSICIONAR_EQUIPAMENTO',elementos,'USUARIO',estado,antes=a,depois=b)
        if any(b.get(k)!=(a or {}).get(k) for k in ('montante','jusante')):
            yield registro(foto,r,'ORIENTAR_EQUIPAMENTO',elementos,'USUARIO',estado,antes=a,depois=b)


def historico(foto,revisoes,cancelar=None):
    """Não duplica históricos. O estado aplicado sempre exige evidência da fotografia."""
    hip=foto.get('hipotese') or {}
    h=hip.get('uuid')
    por_rev={r['rev']:r for r in revisoes}
    rels={r['uuid']:r for r in foto.get('participantes',()) if r['tipo'] in ('CONEXAO','PIPE')}
    relevantes=set(rels)
    refs_hip=[]
    cursor=hip
    while cursor:
        refs_hip.append(cursor)
        relevantes.update(cursor.get('vinculos',{}))
        cursor=por_rev.get((cursor.get('hipotese_origem') or {}).get('rev'))
        if cursor in refs_hip:break
    escopos={r.get('uuid') for r in refs_hip}|{foto['uuid']}
    # Relações recém-criadas ficam consultáveis como cadastro até participarem de uma hipótese.
    for r in revisoes:
        if r['tipo'] in ('CONEXAO','PIPE') and (r.get('contexto_veredito') or {}).get('execucao')==foto['uuid']:
            relevantes.add(r['uuid'])
    saida={}
    for r in revisoes:
        verificar_cancelamento(cancelar)
        t,u,rev=r['tipo'],r['uuid'],r['rev']
        anterior=por_rev.get(r.get('anterior'))
        if t=='CONEXAO' and u in relevantes:
            aplicado=(rels.get(u) or {}).get('rev')==rev
            for a in _relacao(foto,r,anterior,foto.get('resolucoes_conexoes',{}).get(u) if aplicado else None):saida[a['uid']]=a
        elif t=='PIPE' and u in relevantes:
            estado=('REVERTIDA' if r.get('excluido') else 'APLICADA' if (rels.get(u) or {}).get('rev')==rev and
                    u in foto.get('propostas_aplicadas',()) else 'PENDENTE')
            ato=registro(foto,r,'PIPE_COMPLEMENTAR',[u,*[x for x,_ in r.get('portas',())]],procedencia(r),estado,
                         antes=anterior,depois=r,chave=u)
            saida[ato['uid']]=ato
        elif t in ('MODELBUILDER_USO_PIPES','MODELBUILDER_ASSOC_EQUIP') and r.get('escopo') in escopos:
            for a in _colecao(foto,r,anterior):saida[a['uid']]=a
        elif t=='MODELBUILDER_SUGESTOES_EQUIP' and r.get('execucao')==foto['uuid']:
            for u,s in r.get('itens',{}).items():
                verificar_cancelamento(cancelar)
                if s['estado']!='SUGERIDA':continue
                e=registro(foto,r,'CANDIDATA',[u,*[p['parte'] for p in s.get('candidatos',())]],
                           'INFERENCIA','SUGERIDA',depois=s,chave=u)
                saida[e['uid']]=e
        elif t=='MODELBUILDER_CORRECAO' and (r.get('topologia_uid')==foto['uuid'] or (r.get('hipotese_nova') or {}).get('uuid')==h):
            a=registro(foto,r,'CORRIGIR_TOPOLOGIA',[r.get('elemento_uid'),r.get('parte')],'DERIVADA',
                       'CONFIRMADA' if r.get('estado')=='APLICADA' else 'REVERTIDA' if r.get('estado')=='REVERTIDA' else 'PENDENTE',
                       antes=(anterior or {}).get('operacao'),depois=r)
            saida[a['uid']]=a
            if portas:=r.get('excecao_agrupamento'):
                a=registro(foto,r,'EXCECAO_LOCAL',[r.get('elemento_uid'),*[p[0] for p in portas]],'DERIVADA',
                           'APLICADA' if (r.get('hipotese_nova') or {}).get('rev')==hip.get('rev') else 'CONFIRMADA',
                           depois=portas)
                saida[a['uid']]=a
        elif t=='HIPOTESE' and u==h and hip.get('data_utc','')>=r.get('data_utc',''):
            _dados_hipotese(foto,r,anterior or por_rev.get((r.get('hipotese_origem') or {}).get('rev'),{}),por_rev,saida)
    por_foto={r.get('rev') for r in revisoes}
    for u,r in rels.items():
        verificar_cancelamento(cancelar)
        if r.get('rev') in por_foto:continue
        if r['tipo']=='CONEXAO':
            for a in _relacao(foto,r,None,foto.get('resolucoes_conexoes',{}).get(u)):saida[a['uid']]=a
        else:
            a=registro(foto,r,'PIPE_COMPLEMENTAR',[u],'USUARIO',
                       'APLICADA' if u in foto.get('propostas_aplicadas',()) else 'PENDENTE',depois=r,chave=u)
            saida[a['uid']]=a
    for r in foto.get('diagnosticos',()):
        verificar_cancelamento(cancelar)
        if r.get('tipo') in ('CONEXAO_T','EXTREMIDADES_PROXIMAS','CRUZAMENTO') and r.get('situacao')=='CANDIDATA':
            a=registro(foto,r,'CANDIDATA',[r['uid'],*r.get('tubos',())],'INFERENCIA','SUGERIDA',
                       depois={k:r.get(k) for k in ('tipo','portas','distancia_m')})
            saida[a['uid']]=a
    return list(saida.values())


def divisoes_foto(foto,cancelar=None):
    for e in foto['arestas']:
        verificar_cancelamento(cancelar)
        if (e['inicio'],e['fim'])==(0.,1.):continue
        u=digest(['segmento_gis',e['tubo'],e['inicio'],e['fim']])
        yield registro(foto,dict(uid=u,rev=(foto.get('hipotese') or {}).get('rev')),'DIVISAO_PIPE',
                       [u,e['tubo'],e['a'],e['b']],'DERIVADA','APLICADA',
                       depois={k:e[k] for k in ('inicio','fim','a','b')})


def _dados_hipotese(foto,r,ant,por_rev,saida):
    hip=foto.get('hipotese') or {}
    estado='APLICADA' if r['rev']==hip.get('rev') else 'CONFIRMADA'
    a,b=ant.get('vinculos',{}),r.get('vinculos',{})
    for u in sorted(a.keys()|b.keys()):
        if a.get(u)==b.get(u):continue
        ref=por_rev.get(b.get(u) or a.get(u),{})
        if ref.get('tipo') not in ('CONEXAO','PIPE'):continue
        ato=registro(foto,r,'PARTICIPACAO',[u,*[p for p,_ in ref.get('portas',())]],'USUARIO',estado,
                     antes=dict(incluida=u in a,rev=a.get(u)),depois=dict(incluida=u in b,rev=b.get(u)))
        saida[ato['uid']]=ato
    pa=ant.get('configuracao',{}).get('parametros',{})
    pb=r.get('configuracao',{}).get('parametros',{})
    for u in set(pa.get('pipes_excluidos',()))^set(pb.get('pipes_excluidos',())):
        ato=registro(foto,r,'PARTICIPACAO',[u],'USUARIO',estado,antes=u not in pa.get('pipes_excluidos',()),
                     depois=u not in pb.get('pipes_excluidos',()))
        saida[ato['uid']]=ato
    for k,v in pb.items():
        if 'exce' in k.casefold() and v!=pa.get(k):
            portas=[p[0] for par in v for p in par if isinstance(p,(list,tuple)) and p] if isinstance(v,list) else []
            ato=registro(foto,r,'EXCECAO_LOCAL',portas,'DERIVADA',estado,antes=pa.get(k),depois=v)
            saida[ato['uid']]=ato


def chaves(r):
    return {r[k] for k in ('uid','no_topologico','equipamento_uid','feicao','parte','original','proposta',
                           'segmento_anterior','WNA_ORIG_UID') if r.get(k)}


def resumir(linhas,atos,hipotese=None):
    indice=defaultdict(list)
    for a in atos:
        for u in a['elementos']:indice[u].append(a)
    saida=[]
    for r in linhas:
        rs={a['uid']:a for u in chaves(r) for a in indice[u]}
        rank={'APLICADA':3,'INVALIDADA':2,'CONFIRMADA':2,'REVERTIDA':2,'PENDENTE':1,'SUGERIDA':0}
        ordem=lambda a:(rank.get(a['estado'],0),a.get('data_utc') or '',a['uid'])
        a=max(rs.values(),key=ordem,default=None)
        if a and len({x['acao'] for x in rs.values() if x['estado']!='SUGERIDA'})>1:
            a=dict(a,acao='MULTIPLAS')
        saida.append(dict(r,**campos(a,hipotese=hipotese)))
    return saida


def materializacao(previa,pipes,nos,equipamentos,config=None,meta=None,cancelar=None):
    m=previa['manifesto']
    operacoes=[r for r in previa['operacoes'] if r.get('uuid')]
    foto=dict(uuid=m['execucao'],hipotese=m.get('hipotese'),data_utc=m.get('data_utc'),
              resolucoes_conexoes={r['uuid']:r.get('resultado') for r in operacoes},
              participantes=operacoes,propostas_aplicadas=m.get('propostas_aplicadas',()))
    atos={a['uid']:a for a in (previa.get('intervencoes') or historico(foto,[]))}
    perfil=(config or {}).get('referencia_perfil') or {}

    def incluir(r,acao,elementos,estado='APLICADA',origem='DERIVADA',**dados):
        a=registro(foto,r,acao,elementos,origem,estado,**dados)
        atos[a['uid']]=a

    for r in pipes:
        verificar_cancelamento(cancelar)
        u=r['uid']
        if r.get('natureza')=='DIVISAO_VIRTUAL' or r.get('segmento_anterior'):
            acao='DIVISAO_PIPE' if r.get('inicio',0.)!=0 or r.get('fim',1.)!=1 else 'CORRIGIR_TOPOLOGIA'
            incluir(dict(r,rev=m.get('hipotese',{}).get('rev') if m.get('hipotese') else None),acao,[u],
                   antes=dict(original=r['original'],segmento_anterior=r.get('segmento_anterior')),
                   depois={k:r.get(k) for k in ('inicio','fim','natureza','no_a','no_b')})
        if r.get('decisao_perfil') or r.get('uso_pipe_rev'):
            incluir(dict(uid=r.get('decisao_perfil') or u,rev=perfil.get('rev') or r.get('uso_pipe_rev'),
                        nota=r.get('justificativa_exportacao') or r.get('justificativa_uso')),
                    'ATIVIDADE_PIPE',[u],origem='USUARIO',depois={k:r.get(k) for k in ('atividade','funcao','exportacao')})
    por_nativo={}
    for r in nos:
        verificar_cancelamento(cancelar)
        if u:=r.get('equipamento_uid'):
            incluir(r,'MATERIALIZAR_NO',[r['uid'],r.get('no_topologico'),u],
                    depois=dict(tipo=r.get('tipo_modelbuilder'),label=r.get('WNA_LABEL')))
            if no:=r.get('no_topologico'):por_nativo[no]=r['uid']
    for r in pipes:
        if r.get('no_a') in por_nativo or r.get('no_b') in por_nativo:
            incluir(r,'START_STOP',[r['uid']],antes=[r.get('no_a'),r.get('no_b')],
                    depois=[r.get('mb_inicio'),r.get('mb_fim')])
    preparados={r['uid']:r for r in (meta or {}).get('inventario_equipamentos',())}
    for e in equipamentos:
        verificar_cancelamento(cancelar)
        u=e['uid']
        a=e.get('associacao_modelagem') or {}
        if a:
            estado=('INVALIDADA' if e.get('associacao_invalida') else 'APLICADA' if
                    preparados.get(u,{}).get('situacao')=='PRONTO_MODELBULDER' else 'CONFIRMADA')
            if a.get('estado')=='PENDENTE':estado='PENDENTE'
            tipo='RECUSAR_ASSOCIACAO' if e.get('sem_associacao_modelagem') else 'ASSOCIAR_EQUIPAMENTO'
            incluir(dict(uid=u,rev=a.get('rev'),nota=a.get('nota')),tipo,[u,a.get('parte')],estado,'USUARIO',depois=a)
        if meta and preparados.get(u,{}).get('situacao')!='PRONTO_MODELBULDER':
            incluir(e,'INVENTARIO_PENDENTE',[u],'PENDENTE',depois=preparados.get(u))
    for r in (meta or {}).get('omissoes_perfil',()):
        verificar_cancelamento(cancelar)
        incluir(dict(r,rev=perfil.get('rev')),'OMITIR_EXPORTACAO',[r['uid'],r.get('original')],origem='USUARIO',depois=r)
    return list(atos.values())
