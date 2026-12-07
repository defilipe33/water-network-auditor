"""Inventário cadastral e prévia derivada para conferência antes do ModelBuilder."""

from collections import Counter
from contextlib import closing
from itertools import chain
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory

from auditoria_fronteiras.entradas import digest
from auditoria_fronteiras.modelos import verificar_cancelamento
from .dependencias_gis import RedeGIS
from . import conjuntos_modelagem as conjuntos
from .exportar_macro_origem import NOS, PIPES, REAIS, _csv, _vetor
from . import intervencoes_gis as interv
from .topologia_derivada import preparar as materializar
from .publicar_pasta_gis import publicar
from .valores_exportacao_gis import normalizar
from .destino_modelbuilder import nome_pacote, preparar as preparar_destino
from .atributos_camadas_exportadas import CamposExportados, COLUNAS_REFERENCIA


VERSAO=1
ATIVIDADES=('ATIVO','INATIVO','A_DEFINIR')
ATIVIDADE_MODELBLDR={'ATIVO':1,'INATIVO':0,'A_DEFINIR':None}
PIPE_CAMPOS={k:v for k,v in PIPES.items() if k not in ('bloco','corredor','continuidade')}
PIPE_CAMPOS.update(camada='camada', procedencia='proced', situacao='situacao',
                   participacao='particip', condicao_topologica='cond_topo', atividade='atividade',
                   funcao='funcao',participacao_pretendida='part_prev',uso_pipe_rev='uso_rev',
                   exportacao='exportar',decisao_perfil='dec_perfil',justificativa_exportacao='just_exp',
                   divergencia_atividade='div_ativ')


def _condicao(foto,origens,cancelar):
    if not foto['arestas']:return {}
    r=RedeGIS(foto,origens,cancelar)
    etiquetas,grupos=r.componentes(cancelar=cancelar)
    maiores=max((len(nos) for nos,_ in grupos),default=0)
    por_parte={}
    for e,(a,_,_,_) in zip(foto['arestas'],r.arestas):
        i=etiquetas[a]
        ns,bits=grupos[i]
        por_parte.setdefault(e['tubo'],set()).add((
            'COM_ORIGEM' if bits else 'SEM_ORIGEM' if r.origens else 'INDETERMINADO',
            'ISOLADO' if len(ns)<maiores else 'COMPONENTE_PRINCIPAL'))
    return por_parte


def preparar(foto,inventario,*,modo_atividade='A_DEFINIR',atividades=None,contagem=None,origens=None,cancelar=None):
    """Relaciona o universo cadastral à fotografia somente por identidade de parte."""
    if modo_atividade not in ('A_DEFINIR','FORA_INATIVO','NA_HIPOTESE_ATIVO'):
        raise ValueError('Escolha uma regra de atividade pretendida compatível.')
    atividades=atividades or {}
    if set(atividades.values())-set(ATIVIDADES):
        raise ValueError('Há uma atividade pretendida desconhecida.')
    tubos,junctions,equipamentos,areas,avisos=inventario
    originais={t['uid']:t for t in tubos}
    partes={t['uid']:t for t in foto['tubos']}
    resolucoes=foto.get('resolucoes_conexoes',{})
    propostas=set(foto.get('propostas_aplicadas',()))
    complementos={r['uuid']:r for r in foto.get('participantes',()) if r['tipo']=='PIPE'}
    indices=[i for i,e in enumerate(foto['arestas']) if e['tubo'] in originais
             or partes[e['tubo']].get('proposta_uid') in propostas]
    pipes,nos,divisoes,pendencias=materializar(foto,cancelar,indices=indices,tolerar_pontas=True)
    no_por_uid={n['uid']:dict(n) for n in nos}
    ids_foto={n['uid'] for n in foto['nos']}
    topologia_incompleta=any(e.get('a') not in ids_foto or e.get('b') not in ids_foto for e in foto['arestas'])
    condicao={} if topologia_incompleta else _condicao(foto,origens,cancelar)
    if topologia_incompleta:
        pendencias.append(dict(motivo='Existem pontas sem nó na fotografia. A condição de alcance ficou indeterminada.'))
    usadas={p['parte'] for p in pipes}
    sem_inventario=sorted(set(partes)-usadas-set(originais))
    for u in sem_inventario:
        pendencias.append(dict(parte=u,motivo='Parte da fotografia sem identidade correspondente no inventário atual.'))
    for u,t in originais.items():
        verificar_cancelamento(cancelar)
        if u in usadas:continue
        g=t['geom']
        extremos=g.asPolyline()
        if len(extremos)<2:
            pendencias.append(dict(parte=u,motivo='Geometria sem início e fim materializáveis.'))
            continue
        ids=[]
        for lado,p in enumerate((extremos[0],extremos[-1])):
            no=digest(['no-cadastro-externo',u,lado])
            ids.append(no)
            no_por_uid[no]=dict(uid=no,xy=[p.x(),p.y()],portas=[[u,float(lado)]],natureza='EXTREMIDADE_NAO_ANALISADA')
        pipes.append(dict(uid=digest(['segmento_gis',u,0.,1.]),original=t['feicao'],parte=u,gis_id=t['id'],
                          no_a=ids[0],no_b=ids[1],inicio=0.,fim=1.,comprimento_m=g.length(),
                          diametro_mm=t.get('diametro_mm'),material=t.get('material'),fontes=t['fontes'],
                          proposta=None,natureza='CADASTRO',wkb=bytes(g.asWkb())))
    identidades=set()
    for r in pipes:
        verificar_cancelamento(cancelar)
        u=r['parte']
        t=originais.get(u,partes.get(u,{}))
        dentro=u in usadas
        alcance=condicao.get(u,())
        natureza=r['natureza']
        proposta=r.get('proposta')
        contexto=complementos.get(proposta,{})
        estado=contexto.get('situacao','PROPOSTA')
        prov=('CADASTRO_COMPLEMENTAR' if estado in ('INFORMADA','A_CONFIRMAR') else 'INTERVENCAO_USUARIO') if proposta else (
            'DERIVADO' if natureza=='DIVISAO_VIRTUAL' else 'GIS_ORIGINAL')
        situacao=({'INFORMADA':'EXISTENTE_INFORMADO','A_CONFIRMAR':'EXISTENTE_A_CONFIRMAR',
                   'HIPOTETICA':'HIPOTETICO'}.get(estado,'PROPOSTO') if proposta else 'EXISTENTE_CADASTRADO')
        estados={x[0] for x in alcance}
        topologia=('PARCIAL' if len(estados)>1 else next(iter(estados))) if dentro and estados else 'NAO_ANALISADO'
        regra=('INATIVO' if modo_atividade=='FORA_INATIVO' and not dentro else
               'ATIVO' if modo_atividade=='NA_HIPOTESE_ATIVO' and dentro else 'A_DEFINIR')
        r.update(label=t.get('label'),camada=t.get('camada'),procedencia=prov,
                 situacao=situacao,
                 participacao='INCLUIDO' if dentro else 'NAO_INCLUIDO',
                 condicao_topologica=topologia,componente=sorted({x[1] for x in alcance}) if dentro else [],
                 atividade=atividades.get(r['original'],regra),revisao_intervencao=contexto.get('rev'),
                 funcao=t.get('classificacao'),fid_origem=t.get('fid_origem'),justificativa_uso='')
        if r['uid'] in identidades:raise ValueError('A prévia contém segmentos com identidade duplicada.')
        identidades.add(r['uid'])
    vinculadas={p[1] for n in no_por_uid.values() for p in n['portas'] if p[0]=='J'}
    for j in junctions:
        verificar_cancelamento(cancelar)
        if j['uid'] in vinculadas:continue
        p=j['geom'].asPoint()
        u=digest(['junction-cadastral-nao-analisada',j['uid']])
        no_por_uid[u]=dict(uid=u,xy=[p.x(),p.y()],portas=[['J',j['uid']]],natureza='JUNCTION_CADASTRADA')
    junctions_cadastrais={j['uid']:j for j in junctions}
    for n in no_por_uid.values():
        verificar_cancelamento(cancelar)
        refs={p[1] for p in n['portas'] if p[0]=='J'}
        if len(refs)==1 and (j:=junctions_cadastrais.get(next(iter(refs)))):
            n.update(original=j['feicao'],gis_id=j.get('id'),label=j.get('label'),camada=j.get('camada'),
                     procedencia='GIS_ORIGINAL',situacao='EXISTENTE_CADASTRADO')
    participantes=[dict(r,resultado=resolucoes.get(r['uuid'],'CONSIDERADO'))
                   for r in foto.get('participantes',()) if r['tipo'] in ('CONEXAO','PIPE','ORIGEM')]
    metr=dict(Counter(r['atividade'] for r in pipes))
    cobertura=dict(pipes_originais=len({t['feicao'] for t in tubos}),
                   originais_materializados=len({r['original'] for r in pipes if not r['proposta']}),
                   pipes_divididos=len({p['original'] for p in pipes if p['natureza']=='DIVISAO_VIRTUAL'}),
                   segmentos=len(pipes),segmentos_derivados=sum(r['natureza']=='DIVISAO_VIRTUAL' for r in pipes),
                   complementares=len({r['proposta'] for r in pipes if r['proposta']}),
                   fora_da_hipotese=sum(r['participacao']=='NAO_INCLUIDO' for r in pipes),
                   sem_origem=sum(r['condicao_topologica']=='SEM_ORIGEM' for r in pipes),
                   atividade=metr,junctions=len(no_por_uid),equipamentos=len(equipamentos),
                   conexoes_aplicadas=sum(x=='APLICADA' for x in resolucoes.values()),
                   conexoes_pendentes=sum(x not in ('APLICADA','SEPARADA') for x in resolucoes.values()),
                   sem_diametro=sum(r['diametro_mm'] is None for r in pipes))
    cadastro=[{k:t.get(k) for k in ('uid','feicao','categoria','id','label','fontes','camada','classificacao',
                                   'origem','atributos_originais')} for t in chain(tubos,junctions,equipamentos,areas)]
    manifesto=dict(versao=VERSAO,escopo='CADASTRO_COMPLETO',projeto=foto['projeto_uid'],execucao=foto['uuid'],
                   hipotese=foto.get('hipotese'),crs=foto['crs'],unidades={'comprimento':'m','diametro':'mm'},
                   data_utc=foto.get('data_utc'),propostas_aplicadas=sorted(propostas),
                   tolerancia_grafo_m=foto.get('parametros',{}).get('tolerancia'),
                   origens=foto['origens_validas'] if origens is None else origens,
                   regra_atividade=modo_atividade,contagens=cobertura,fontes=contagem or {},avisos=avisos,
                   atividades_explicitas=atividades,
                   pendencias=pendencias,divisoes=divisoes,
                   lacunas=bool(avisos or pendencias or cobertura['originais_materializados']!=cobertura['pipes_originais']))
    eq_topologia={r['uid']:r for r in foto.get('equipamentos',())}
    eqs=[dict(r,declaracoes=r.get('declaracoes') or eq_topologia.get(r['uid'],{}).get('declaracoes',[]),
              participacao='INCLUIDO' if r['uid'] in eq_topologia else 'NAO_INCLUIDO',
              atividade=atividades.get(r['feicao'],'A_DEFINIR'),procedencia='GIS_ORIGINAL') for r in equipamentos]
    previa=dict(pipes=pipes,nos=list(no_por_uid.values()),cadastro=cadastro,operacoes=participantes,
                equipamentos=eqs,areas=areas,manifesto=manifesto)
    manifesto['assinatura_topologia_exportavel']=conjuntos.assinatura(previa)
    return previa


def validar_modelbuilder(previa,configuracao,*,selecoes=(),escopo=None,cancelar=None):
    from .modelbuilder_gis import preparar
    previa=_normalizar_previa(previa,cancelar)
    previa=_decisoes_pacote(previa,configuracao,cancelar)
    selecoes=_selecoes_modelbuilder(previa,selecoes,escopo)
    pipes,nos,_,associacoes=conjuntos.preparar_exportacao(previa,selecoes,escopo=escopo,cancelar=cancelar)
    _,_,_,pendencias,meta=preparar(previa,pipes,nos,associacoes,dict(configuracao,validar=True),cancelar)
    return pendencias,meta


def _decisoes_pacote(previa,configuracao,cancelar):
    from .gestao_modelagem import aplicar_perfil
    return aplicar_perfil(previa,configuracao['perfil'].get('decisoes_pipes',{}),cancelar)


def _originais_da_feicao(r,cadastro):
    direta=r.get('parte') or r.get('equipamento_uid') or r['uid']
    if direta in cadastro:
        return [cadastro[direta]]
    return [cadastro[u] for u in dict.fromkeys(p[1] for p in r.get('portas',()) if p[0]=='J') if u in cadastro]


def _atividade_mb(r):
    return ATIVIDADE_MODELBLDR.get(r.get('WNA_ATIVO',r.get('atividade')))


def _selecoes_modelbuilder(previa,selecoes,escopo):
    from .gestao_modelagem import selecoes_de_uso
    ids={r.get('uuid') for r in selecoes}
    return (*selecoes,*(r for r in selecoes_de_uso(previa,escopo) if r['uuid'] not in ids))


def _normalizar_previa(previa,cancelar):
    pendencias=[]
    dados={}
    for k in ('cadastro','equipamentos','operacoes','nos','pipes','areas','intervencoes'):
        dados[k]=[]
        for i,r in enumerate(previa.get(k,())):
            verificar_cancelamento(cancelar)
            geom=r.get('wkb') if k=='pipes' else None
            d=normalizar({key:v for key,v in r.items() if key!='wkb' or k!='pipes'},
                         pendencias,f"{k}.{r.get('uid') or i}")
            if k=='pipes':d['wkb']=geom
            dados[k].append(d)
    m=normalizar(previa['manifesto'],pendencias,'manifesto')
    m['serializacao_pendencias']=pendencias
    return dict(previa,**dados,manifesto=m)


def exportar(previa,pasta,formato,cancelar=None,etapa=lambda *_:None,*,selecoes=(),somente_conjuntos=False,
             modelbuilder=None,escopo=None,base_labels=None,nome_saida=None):
    from osgeo import ogr, osr

    if formato not in ('GPKG','ESRI Shapefile') and not (modelbuilder and formato=='CSV'):
        raise ValueError('Escolha GeoPackage ou Shapefile.')
    previa=_normalizar_previa(previa,cancelar)
    if modelbuilder:previa=_decisoes_pacote(previa,modelbuilder,cancelar)
    m=dict(previa['manifesto'])
    destino=preparar_destino(Path(pasta),nome_saida or nome_pacote(m['execucao']))
    crs=osr.SpatialReference()
    if crs.SetFromUserInput(m['crs'])!=0:raise ValueError('CRS de exportação inválido.')
    if modelbuilder and not somente_conjuntos:
        selecoes=_selecoes_modelbuilder(previa,selecoes,escopo)
    pipes,nos,catalogo,associacoes=conjuntos.preparar_exportacao(
        previa,selecoes,somente_conjuntos=somente_conjuntos,escopo=escopo,cancelar=cancelar)
    catalogo=normalizar(catalogo,m['serializacao_pendencias'],'conjuntos')
    pipe_campos={**PIPE_CAMPOS,**conjuntos.CAMPOS}
    no_campos={**NOS,**conjuntos.CAMPOS}
    pipe_campos.update(interv.CAMPOS)
    no_campos.update(interv.CAMPOS)
    pontos={'junctions':nos}
    reais=REAIS
    if modelbuilder:
        from . import modelbuilder_gis as mb
        etapa(0,'Conferindo integridade e referências Start e Stop Node')
        pipes,tipos,esperado,pendencias,manifesto_mb=mb.preparar(
            previa,pipes,nos,associacoes,dict(modelbuilder,base_labels=base_labels),cancelar)
        pontos={nome:tipos[tipo] for tipo,nome in mb.CAMADAS.items()
                if tipos[tipo] or tipo=='JUNCTION'}
        pipe_campos.update(mb.CAMPOS_PIPE)
        no_campos.update(mb.CAMPOS_NO)
        no_campos.update(mb.CAMPOS_EQUIPAMENTO)
        if formato!='ESRI Shapefile':no_campos['WNA_EQUIP_UID']='WNA_EQUIP_UID'
        reais=REAIS | mb.CAMPOS_REAIS
        if formato=='CSV':
            from .investigacao_gis import geometria
            pipe_campos['mb_wkt']='MB_WKT'
            for r in pipes:
                verificar_cancelamento(cancelar)
                r['mb_wkt']=geometria(r['wkb'].hex()).asWkt()
    else:
        from .labels_modelagem import reservar
        rotulos=reservar([dict(uid=r['uid'],tipo=t,label=r.get('label'),original=r.get('WNA_ORIG_UID'))
                        for t,rs in (('PIPE',pipes),('JUNCTION',nos)) for r in rs],m['projeto'],m['execucao'],
                        base=base_labels,gravar=True,cancelar=cancelar)
        for r in chain(pipes,nos):r['WNA_LABEL']=rotulos[r['uid']]
        for a in associacoes:
            a['label_previsto']=rotulos.get(a['elemento_uid'])
            if a['tipo_elemento']=='EQUIPAMENTO':
                a['situacao_participacao']='SOMENTE_INVENTARIO'
    for r in chain(pipes,*pontos.values()):r['WNA_ATV_MB']=_atividade_mb(r)
    pipe_campos['WNA_ATV_MB']='WNA_ATV_MB'
    no_campos['WNA_ATV_MB']='WNA_ATV_MB'
    m.update(esquema_wna=conjuntos.VERSAO,conjuntos=len(catalogo),associacoes=len(associacoes),
             exportacao='SELECOES' if somente_conjuntos else 'CADASTRO_COMPLETO',
             elementos_exportados={'PIPE':len(pipes),'JUNCTION':len(nos)})
    if modelbuilder:
        m.update(exportacao=modelbuilder['escopo'],elementos_exportados=manifesto_mb['quantidades'],
                 incompleto=manifesto_mb['incompleto'],excluidos=manifesto_mb['excluidos'])
    hip=(m.get('hipotese') or {}).get('uuid')
    eq_ids={a['elemento_uid'] for a in associacoes if a['tipo_elemento']=='EQUIPAMENTO'}
    eq_inventario=[dict(r,wkb=r.get('wkb_original') or r.get('wkb'),categoria=r.get('categoria_gis',r['categoria']))
                   for r in previa['equipamentos'] if not somente_conjuntos or r['uid'] in eq_ids]
    rastros=interv.materializacao(previa,pipes,list(chain.from_iterable(pontos.values())),eq_inventario,modelbuilder,
                                  manifesto_mb if modelbuilder else None,cancelar)
    if somente_conjuntos:
        ids=set().union(*(interv.chaves(r) for r in chain(pipes,*pontos.values(),eq_inventario)))
        refs={r.get('conexao_uid') for r in associacoes if r.get('conexao_uid')}
        rastros=[r for r in rastros if ids.intersection(r['elementos']) or r['registro'] in refs]
    pipes=interv.resumir(pipes,rastros,hip)
    pontos={nome:interv.resumir(rs,rastros,hip) for nome,rs in pontos.items()}
    eq_inventario=interv.resumir(eq_inventario,rastros,hip)
    m['intervencoes']=dict(quantidade=len(rastros),tabela='WNA_INTERVENCOES',referencia='WNA_REF',
                         hip=hip,execucao=m['execucao'])
    etapa(0,'Gravando cadastro, derivados e tabelas de procedência')
    with TemporaryDirectory(prefix='.cadastro_',dir=pasta) as arq:
        saida=Path(arq)/'saida'
        saida.mkdir()
        gpkg=saida/'cadastro_modelagem.gpkg'
        camadas_auxiliares={}
        if modelbuilder or eq_ids:
            from collections import defaultdict
            grupos=defaultdict(list)
            for r in eq_inventario:grupos['inventario_'+r['categoria'].lower()].append(r)
            if modelbuilder:
                for r in previa['areas']:grupos['referencia_'+r['categoria'].lower()].append(r)
            campos_aux=dict(uid='WNA_UID',feicao='WNA_ORIG',id='WNA_ID_GIS',categoria='CATEGORIA',label='LABEL',
                            camada='FONTE',procedencia='PROCED',atividade='ATIVIDADE')
            campos_aux.update(interv.CAMPOS)
            camadas_auxiliares={nome:(ogr.wkbMultiPoint if nome.startswith('inventario_') else ogr.wkbMultiPolygon,rs)
                                for nome,rs in grupos.items() if nome.isascii() and nome.replace('_','').isalnum()}
        ds=None
        inventario={r['uid']:r for r in previa['cadastro']}
        atributos={}
        def feicoes(nome,tipo,campos,rs,*,tipos_reais=reais):
            preservar=CamposExportados(nome,rs,lambda r:_originais_da_feicao(r,inventario),
                (campos.values() if formato=='ESRI Shapefile' else campos),formato,m.get('fontes',{}),cancelar)
            atributos[nome]=preservar
            if formato!='CSV':
                _vetor(saida,formato,nome,tipo,campos,rs,crs,cancelar,ds,reais=tipos_reais,
                       inteiros=('WNA_ATV_MB','WNA_MODIF'),atributos=preservar)
        try:
            if formato=='GPKG':ds=ogr.GetDriverByName(formato).CreateDataSource(str(gpkg))
            feicoes('pipes',ogr.wkbLineString,pipe_campos,pipes)
            for nome,linhas in pontos.items():
                feicoes(nome,ogr.wkbPoint,no_campos,linhas)
            for nome,(tipo,linhas) in camadas_auxiliares.items():
                feicoes(nome,tipo,campos_aux,linhas)
            conexoes=_conexoes_exportadas(tabelas_operacoes(previa,associacoes,somente_conjuntos),m)
            if conexoes:
                feicoes('conexoes_wna',ogr.wkbPoint,dict(uid='UID',nome='NOME',resultado='RESULTADO',**interv.CAMPOS),
                        interv.resumir(conexoes,rastros,hip))
        finally:
            if ds is not None:ds.Destroy()
        referencias=[r for a in atributos.values() for r in a.referencias]
        dicionario=[r for a in atributos.values() for r in a.dicionario()]
        m['atributos_gis']=dict(colunas=len(dicionario),inventario='inventario_cadastral',
                               referencias='WNA_REFERENCIAS_ATRIBUTOS',dicionario='WNA_DICIONARIO_ATRIBUTOS')
        tabelas={
            'inventario_cadastral':previa['cadastro'],
            'operacoes_topologicas':previa['operacoes'],
            'estado_pipe':[{k:v for k,v in r.items() if k!='wkb'} for r in pipes],
            'portas_junction':nos,
            'equipamentos_inventariados':eq_inventario,
            'areas_auxiliares':previa['areas'],
            'referencias_atributos':referencias,
            'dicionario_atributos':dicionario,
            'validacao': [m],
        }
        if somente_conjuntos:
            originais={r['original'] for r in pipes}|{r['WNA_ORIG_UID'] for r in nos}
            refs={a['conexao_uid'] for a in associacoes if a['conexao_uid']}
            tabelas['inventario_cadastral']=[r for r in previa['cadastro'] if r['feicao'] in originais or r['uid'] in originais|eq_ids]
            tabelas['operacoes_topologicas']=[r for r in previa['operacoes'] if r['uuid'] in refs]
            tabelas['areas_auxiliares']=[]
        if formato=='GPKG':
            with closing(sqlite3.connect(gpkg)) as con, con:
                for nome,rs in tabelas.items():
                    con.execute(f'CREATE TABLE {nome} (fid INTEGER PRIMARY KEY, uid TEXT, dados_json TEXT NOT NULL)')
                    con.execute('INSERT INTO gpkg_contents (table_name,data_type,identifier) VALUES (?,?,?)',
                                (nome,'attributes',nome))
                    for r in rs:
                        verificar_cancelamento(cancelar)
                        con.execute(f'INSERT INTO {nome} (uid,dados_json) VALUES (?,?)',
                                    (r.get('uid',r.get('uid_exportado',r.get('uuid'))),
                                     json.dumps(r,ensure_ascii=False,allow_nan=False)))
                _tabela_associacoes(con,catalogo,associacoes,cancelar)
                _tabela_intervencoes(con,rastros,cancelar)
        _csv(saida,'pipes',(*pipe_campos,'fontes','componente'),pipes,cancelar)
        for nome,linhas in pontos.items():
            _csv(saida,nome,(*no_campos,'xy','portas','equipamento_uid'),linhas,cancelar)
        _csv(saida,'inventario_cadastral',('uid','feicao','id','label','categoria','fontes','camada','atributos_originais'),
             tabelas['inventario_cadastral'],cancelar)
        _csv(saida,'WNA_REFERENCIAS_ATRIBUTOS',COLUNAS_REFERENCIA,referencias,cancelar)
        _csv(saida,'WNA_INTERVENCOES',interv.COLUNAS,rastros,cancelar)
        (saida/'WNA_DICIONARIO_ATRIBUTOS.json').write_text(json.dumps(dict(campos=dicionario,
            atividade={'WNA_ATIVO':'Texto legado preservado','WNA_ATV_MB':ATIVIDADE_MODELBLDR},
            intervencoes=dict(campos=interv.CAMPOS,tabela='WNA_INTERVENCOES',chave='WNA_REF → uid'),
            inventario='inventario_cadastral.csv · valores JSON originais por uid_cadastro',
            limitacoes='O inventário preserva o valor normalizado e o tipo de origem quando o campo usa armazenamento auxiliar.'),
            ensure_ascii=False,indent=2,allow_nan=False),encoding='utf-8')
        (saida/'operacoes_topologicas.json').write_text(json.dumps(tabelas['operacoes_topologicas'],ensure_ascii=False),encoding='utf-8')
        _csv(saida,'WNA_CONJUNTOS',conjuntos.CATALOGO,catalogo,cancelar)
        _csv(saida,'WNA_ELEMENTO_CONJUNTO',conjuntos.COLUNAS,associacoes,cancelar)
        fontes_diametro=[]
        for u,r in m.get('fontes',{}).items():
            d=r.get('diametro')
            if d:fontes_diametro.append(dict(fonte_uid=u,fonte=r.get('nome'),campo=d['campo'],unidade=d['unidade'],**d['contagens']))
        _csv(saida,'WNA_DIAMETROS_POR_FONTE',('fonte_uid','fonte','campo','unidade','VALIDO','SEM_CAMPO','SEM_UNIDADE',
            'SEM_VALOR','VALOR_INVALIDO'),fontes_diametro,cancelar)
        if catalogo:
            m['consultas']='MINUTAS_CONDICIONADAS_A_CORRESPONDENCIA_E_VALIDACAO_NO_WATERGEMS'
            _consultas(saida,catalogo,associacoes,cancelar)
        if modelbuilder:
            if modelbuilder['perfil']['modo']=='ATUALIZAR':
                from .modelbuilder_conferencia import plano_atualizacao
                if not modelbuilder.get('componentes_anteriores'):
                    raise ValueError('Confira o pacote de referência para preparar a atualização.')
                plano=plano_atualizacao(modelbuilder['componentes_anteriores'],esperado,cancelar,
                                        observado=modelbuilder.get('observado',()))
                _csv(saida,'WNA_PLANO_ATUALIZACAO',('acao','uid','tipo','novos_segmentos','id_modelo','label_modelo',
                    'situacao_destino'),plano,cancelar)
                manifesto_mb.update(atualizacao='PREVIA_EXIGE_CONFERENCIA_DO_MODELO_DESTINO',
                                    referencia_anterior=modelbuilder.get('referencia_anterior'))
            mb.arquivos(saida,esperado,pendencias,manifesto_mb,_csv,cancelar)
            _csv(saida,'WNA_EQUIPAMENTOS_INVENTARIO',('uid','categoria','id','label','wkb','declaracoes',
                 'estado_associacao','atividade','associacao_modelagem','associacao_invalida','atributos_originais'),eq_inventario,cancelar)
            _csv(saida,'WNA_DECISOES_PIPES',('uid','original','gis_id','funcao','atividade','participacao',
                'participacao_pretendida','uso_pipe_rev','justificativa_uso','exportacao','decisao_perfil','justificativa_exportacao'),
                (r for r in pipes if r.get('uso_pipe_rev') or r.get('decisao_perfil')),cancelar)
            _csv(saida,'WNA_AREAS_INVENTARIO',('uid','categoria','id','label','wkb','fontes','atributos_originais'),
                 previa['areas'],cancelar)
        if formato=='ESRI Shapefile':
            m=dict(m,dicionario_shp={'pipes':pipe_campos,**{k:no_campos for k in pontos}})
            if camadas_auxiliares:
                m['dicionario_shp'].update({k:campos_aux for k in camadas_auxiliares})
        (saida/'validacao.json').write_text(json.dumps(m,ensure_ascii=False,indent=2),encoding='utf-8')
        publicar(saida,destino,cancelar)
    return destino


def tabelas_operacoes(previa,associacoes,somente_conjuntos):
    if not somente_conjuntos:return previa['operacoes']
    refs={a.get('conexao_uid') for a in associacoes if a.get('conexao_uid')}
    return [r for r in previa['operacoes'] if r['uuid'] in refs]


def _conexoes_exportadas(operacoes,m):
    from qgis.core import QgsCoordinateReferenceSystem,QgsCoordinateTransformContext
    from .mapa_topologia_gis import _ponto,geometria_referencia
    from .procedencia_conexoes import nome_conexao
    destino=QgsCoordinateReferenceSystem(m['crs'])
    saida=[]
    for r in operacoes:
        if r['tipo']!='CONEXAO':continue
        g=geometria_referencia(r,destino,QgsCoordinateTransformContext())
        if g is None and (pontos:=r.get('pontos_rede')) and r.get('crs_rede')==m['crs']:g=_ponto(pontos[0])
        if g and g.type()==0 and not g.isMultipart():
            saida.append(dict(uid=r['uuid'],nome=nome_conexao(r),resultado=r.get('resultado'),wkb=bytes(g.asWkb())))
    return saida


def _tabela_intervencoes(con,rastros,cancelar):
    colunas=interv.COLUNAS
    con.execute('CREATE TABLE WNA_INTERVENCOES (fid INTEGER PRIMARY KEY, '+','.join(k+' TEXT' for k in colunas)+')')
    con.execute('CREATE UNIQUE INDEX idx_intervencoes_uid ON WNA_INTERVENCOES (uid)')
    con.execute("INSERT INTO gpkg_contents (table_name,data_type,identifier) VALUES ('WNA_INTERVENCOES','attributes','WNA_INTERVENCOES')")
    inserir='INSERT INTO WNA_INTERVENCOES ('+','.join(colunas)+') VALUES ('+','.join('?' for _ in colunas)+')'
    for r in rastros:
        verificar_cancelamento(cancelar)
        con.execute(inserir,tuple(json.dumps(v,ensure_ascii=False) if isinstance(v,(list,dict,tuple,bool)) else v
                                  for v in (r.get(k) for k in colunas)))


def _tabela_associacoes(con,catalogo,associacoes,cancelar):
    for nome,colunas,dados,chave in (
            ('WNA_CONJUNTOS',conjuntos.CATALOGO,catalogo,('uuid',)),
            ('WNA_ELEMENTO_CONJUNTO',conjuntos.COLUNAS,associacoes,('tipo_elemento','elemento_uid','conjunto_uid'))):
        campos=','.join(k+(' REAL' if k in ('inicio','fim') else ' TEXT') for k in colunas)
        con.execute(f"CREATE TABLE {nome} (fid INTEGER PRIMARY KEY, {campos}, UNIQUE ({','.join(chave)}))")
        con.execute('INSERT INTO gpkg_contents (table_name,data_type,identifier) VALUES (?,?,?)',
                    (nome,'attributes',nome))
        sql=f"INSERT INTO {nome} ({','.join(colunas)}) VALUES ({','.join('?' for _ in colunas)})"
        for r in dados:
            verificar_cancelamento(cancelar)
            con.execute(sql,[json.dumps(v,ensure_ascii=False) if isinstance(v,(dict,list,tuple)) else v
                             for k in colunas for v in (r.get(k),)])
    con.execute('CREATE INDEX wna_associacao_conjunto ON WNA_ELEMENTO_CONJUNTO(conjunto_uid)')


def _consultas(saida,catalogo,associacoes,cancelar):
    from collections import defaultdict

    grupos=defaultdict(list)
    for r in associacoes:
        if r['situacao_participacao'] not in ('EXCLUIDO_EXPORTACAO','SOMENTE_INVENTARIO','OMITIDO_PELO_PERFIL'):
            grupos[r['conjunto_uid'],r['tipo_elemento']].append(r['elemento_uid'])
    pasta=saida/'MINUTAS_QUERIES'
    pasta.mkdir()
    indice=[]
    for (uid,tipo),ids in sorted(grupos.items()):
        nome=next(r['nome'] for r in catalogo if r['uuid']==uid)
        ids=sorted(ids)
        for i in range(0,len(ids),100):
            verificar_cancelamento(cancelar)
            lote=ids[i:i+100]
            arquivo=f'{uid}_{tipo}_LOTE_{i//100+1:03d}.txt'
            expr='WNA_UID IN ('+', '.join("'"+u+"'" for u in lote)+')'
            (pasta/arquivo).write_text(expr+'\n',encoding='utf-8')
            indice.append(dict(conjunto_uid=uid,nome=nome,tipo=tipo,arquivo=arquivo,lote=i//100+1,
                               quantidade=len(lote),total=len(ids),validacao='PENDENTE_NO_MODELO_DE_DESTINO'))
    _csv(pasta,'INDICE_QUERIES',('conjunto_uid','nome','tipo','arquivo','lote','quantidade','total','validacao'),
         indice,cancelar)
    (saida/'CRIAR_SELECTION_SETS.txt').write_text(
        'Pacote de preparação de Selection Sets\n\n'
        '1. Abra uma cópia do modelo de destino e confira a execução e a revisão em validacao.json.\n'
        '2. No ModelBuilder, confira o vínculo unívoco entre os elementos de destino e os registros exportados. '
        'Crie um User Data Extension de texto WNA_UID por tipo de elemento e mapeie explicitamente o campo. '
        'A coluna WNA_LABEL é um Label previsto para preparação. Preserve Labels existentes quando houver uma chave confiável.\n'
        '3. Exporte uma FlexTable de cada tipo. Compare WNA_UID e tipo com WNA_ELEMENTO_CONJUNTO.csv. '
        'Resolva chaves ausentes, duplicadas, incompatíveis ou ligadas ao elemento errado antes de continuar.\n'
        '4. No Query Builder, selecione o tipo correspondente e insira o campo pela lista do próprio editor. '
        'Ajuste a minuta se o editor usar outro identificador. Valide a expressão e confira a quantidade de cada lote.\n'
        '5. Crie um Selection Set estático com o primeiro lote conferido e use Add to Selection Set para os seguintes, '
        'quando disponível. Reexecutar uma consulta pode substituir a seleção atual.\n'
        '6. Confira o total de elementos distintos por tipo e seus WNA_UIDs. Reconstrua as pastas usando a categoria '
        'e a subpasta do catálogo, se a sua versão permitir.\n\n'
        'Os arquivos de MINUTAS_QUERIES dependem do campo e da correspondência no modelo de destino.\n'
        'Referência Bentley KB0059255, KB0015896 e KB0014413.\n',encoding='utf-8')
