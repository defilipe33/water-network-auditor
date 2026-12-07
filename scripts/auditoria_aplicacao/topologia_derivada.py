"""Materialização verificável da fotografia GIS em Pipes e Junctions."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from math import isfinite

from qgis.core import QgsCoordinateReferenceSystem, QgsPointXY, QgsWkbTypes

from auditoria_fronteiras.entradas import digest
from auditoria_fronteiras.modelos import verificar_cancelamento
from .investigacao_gis import geometria
from .publicar_pasta_gis import publicar


def preparar(foto,cancelar=None,*,indices=None,tolerar_pontas=False):
    crs = QgsCoordinateReferenceSystem(foto['crs'])
    from auditoria_fronteiras import Parametros
    from auditoria_fronteiras.entradas import crs_processamento
    crs_processamento(Parametros(crs=crs.toWkt()))
    tubos = {t['uid']:t for t in foto['tubos']}
    nos = {n['uid']:n for n in foto['nos']}
    if len(tubos)!=len(foto['tubos']) or len(nos)!=len(foto['nos']):
        raise ValueError('Identidades duplicadas na topologia de origem.')
    divisoes = {}
    for n in nos.values():
        verificar_cancelamento(cancelar)
        for uid,p in n['portas']:
            if uid!='J' and 0<p<1:
                divisoes.setdefault(uid,[]).append((p,n['uid']))
    saida, ids, problemas = [], set(), []
    arestas=foto['arestas'] if indices is None else (foto['arestas'][i] for i in indices)
    for e in arestas:
        verificar_cancelamento(cancelar)
        u = e['tubo']
        if u not in tubos or not tolerar_pontas and (e.get('a') not in nos or e.get('b') not in nos):
            raise ValueError('Aresta sem Pipe ou Junction correspondente.')
        t = tubos[u]
        g = geometria(t.get('wkb'))
        inicio,fim = e['inicio'],e['fim']
        erro = None
        if not g or g.isEmpty() or g.type()!=QgsWkbTypes.LineGeometry or g.isMultipart():
            erro='Segmento sem geometria linear simples.'
        elif not 0<=inicio<fim<=1:
            erro='O intervalo da divisão virtual é inválido.'
        elif (inicio,fim)!=(0.,1.):
            g = type(g)(g.constGet().curveSubstring(inicio*g.length(),fim*g.length()))
        comprimento = g.length() if g else 0.
        ps = g.asPolyline() if g and g.type()==QgsWkbTypes.LineGeometry and not g.isMultipart() else []
        if erro is None and (len(ps)<2 or not isfinite(comprimento) or comprimento<=1e-8):
            erro='Segmento de comprimento nulo ou sem extremidades materializáveis.'
        if erro and not tolerar_pontas:
            raise ValueError(erro)
        chave = digest(['segmento_gis',u,inicio,fim])
        if chave in ids:
            raise ValueError('Segmento duplicado.')
        ids.add(chave)
        pontas=((ps[0],e.get('a')),(ps[-1],e.get('b'))) if ps else ()
        deslocamento = max((p.distance(QgsPointXY(*nos[uid]['xy'])) for p,uid in pontas if uid in nos
                           and len(xy:=nos[uid].get('xy') or ())==2
                           and all(isinstance(v,(float,int)) and isfinite(v) for v in xy)),default=0.)
        if erro:
            problemas.append(dict(segmento=chave, motivo=erro))
        if deslocamento>1e-6:
            problemas.append(dict(segmento=chave,deslocamento_m=deslocamento,
                                  motivo='Ponta geométrica e nó topológico têm coordenadas distintas.'))
        saida.append(dict(uid=chave,original=t.get('feicao') or u,parte=u,gis_id=t.get('id'),no_a=e.get('a'),no_b=e.get('b'),
            inicio=inicio,fim=fim,comprimento_m=comprimento,diametro_mm=t.get('diametro_mm'),
            material=t.get('material'),fontes=t.get('fontes',[]),proposta=t.get('proposta_uid'),
            natureza='PROPOSTA' if t.get('proposta_uid') else 'DIVISAO_VIRTUAL' if u in divisoes else 'CADASTRO',
            wkb=bytes(g.asWkb()) if g and not g.isEmpty() else b'', erro_materializacao=erro))
    if indices is not None:
        usados={r[k] for r in saida for k in ('no_a','no_b')}
        partes={r['parte'] for r in saida}
        return saida,[n for u,n in nos.items() if u in usados],{u:v for u,v in divisoes.items() if u in partes},problemas
    return saida,list(nos.values()),divisoes,problemas


def exportar(foto,pasta,cancelar=None,etapa=lambda *_:None,*,cadastro=(),fontes=None,intervencoes=()):
    from osgeo import ogr,osr
    from contextlib import closing
    import sqlite3
    from . import intervencoes_gis as interv
    from .atributos_camadas_exportadas import CamposExportados
    from .cadastro_exportavel import _tabela_intervencoes
    from .exportar_macro_origem import _csv,_vetor,REAIS
    from .valores_exportacao_gis import normalizar
    etapa(0,'Materializando os segmentos e conferindo suas conexões')
    tubos,nos,divisoes,problemas=preparar(foto,cancelar)
    candidatos={r['uid']:r for r in cadastro}
    rastros=[*intervencoes,*interv.divisoes_foto(foto,cancelar)]
    hip=(foto.get('hipotese') or {}).get('uuid')
    tubos,nos=interv.resumir(tubos,rastros,hip),interv.resumir(nos,rastros,hip)
    epsg=osr.SpatialReference()
    if epsg.ImportFromWkt(foto['crs'])!=0:
        raise ValueError('CRS de exportação inválido.')
    destino=Path(pasta)/('Topologia_previa_'+foto['uuid'][:8]+'_'+uuid4().hex[:8])
    with TemporaryDirectory(prefix='.topologia_',dir=pasta) as temp:
        saida=Path(temp)/'saida'
        saida.mkdir()
        ds=ogr.GetDriverByName('GPKG').CreateDataSource(str(saida/'topologia.gpkg'))
        if not ds:raise OSError('Não foi possível criar o GeoPackage da prévia.')
        configs = (
            ('pipes',ogr.wkbLineString,('uid','original','parte','gis_id','no_a','no_b','inicio','fim',
              'comprimento_m','diametro_mm','material','fontes','proposta','natureza'),tubos),
            ('junctions',ogr.wkbPoint,('uid','natureza','portas'),nos),
        )
        dicionario=[]
        originais=set()
        pendencias_atributos=[]
        def origem(r):
            ids={r['parte']} if r.get('parte') else {p[1] for p in r.get('portas',()) if p[0]=='J'}
            originais.update(ids & candidatos.keys())
            return [normalizar(candidatos[u],pendencias_atributos,u) for u in sorted(ids & candidatos.keys())]
        try:
            for nome,tipo,colunas,linhas in configs:
                campos={k:k for k in (*colunas,*interv.CAMPOS)}
                atributos=CamposExportados(nome,linhas,origem,campos,'GPKG',fontes or {},cancelar)
                _vetor(saida,'GPKG',nome,tipo,campos,linhas,epsg,cancelar,ds,reais=REAIS,
                       inteiros=('WNA_MODIF',),atributos=atributos)
                dicionario.extend(atributos.dicionario())
        finally:ds.Destroy()
        with closing(sqlite3.connect(saida/'topologia.gpkg')) as con, con:
            _tabela_intervencoes(con,rastros,cancelar)
        _csv(saida,'WNA_INTERVENCOES',interv.COLUNAS,rastros,cancelar)
        _csv(saida,'inventario_cadastral',('uid','camada','id','atributos_originais'),
             (normalizar(candidatos[u],pendencias_atributos,u) for u in sorted(originais)),cancelar)
        (saida/'WNA_DICIONARIO_ATRIBUTOS.json').write_text(json.dumps(dicionario,ensure_ascii=False),encoding='utf8')
        validar=dict(execucao=foto['uuid'],projeto=foto['projeto_uid'],hipotese=foto.get('hipotese'),
            algoritmo=foto['algoritmo'],crs=foto['crs'],unidades={'comprimento':'m','diametro':'mm'},
            contagens={'pipes':len(tubos),'junctions':len(nos)},divisoes=divisoes,pendencias=problemas,
            atributos=dict(correspondencias=len(originais),pendencias=pendencias_atributos),
            conexoes=foto.get('resolucoes_conexoes',{}),
            finalidade='Prévia de topologia GIS para conferência. Revisar pendências e campos antes de importar.')
        (saida/'validacao.json').write_text(json.dumps(validar,ensure_ascii=False,indent=2),encoding='utf-8')
        verificar_cancelamento(cancelar)
        publicar(saida,destino,cancelar)
    return destino
