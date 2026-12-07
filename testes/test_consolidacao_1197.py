"""Consulta da fotografia, seletor cartográfico e intervenções 1.19.7."""

from copy import deepcopy
from contextlib import closing
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from osgeo import ogr
from qgis.PyQt.QtCore import Qt,QTimer
from qgis.PyQt.QtTest import QTest
from qgis.PyQt.QtWidgets import QWidget
from qgis.core import QgsCoordinateReferenceSystem,QgsGeometry
from qgis.gui import QgsMapCanvas

import test_modelbuilder_1192 as base
from auditoria_aplicacao import cadastro_exportavel as cadastro
from auditoria_aplicacao import intervencoes_gis as motor
from auditoria_aplicacao import persistencia_grafo_gis as pg
from auditoria_aplicacao.alcance_origens_gis import AlcanceOrigens
from auditoria_aplicacao.mapa_topologia_gis import EscolhaCartografica
from auditoria_aplicacao.procedencia_conexoes import nome_conexao,procedencia


def segmento(uid,wkt,**dados):
    g=QgsGeometry.fromWkt(wkt)
    return dict(uid=uid,feicao=dados.pop('feicao',uid),wkb=bytes(g.asWkb()).hex(),**dados)


class Alcance(unittest.TestCase):
    def test_consulta_compara_a_fotografia_e_conta_pipes_fisicos(self):
        tubos=[segmento('a','LINESTRING(0 0,10 0)',feicao='a-fisico'),
               segmento('a2','LINESTRING(10 0,30 0)',feicao='a-fisico'),
               segmento('b','LINESTRING(40 0,100 0)'),segmento('c','LINESTRING(150 0,200 0)')]
        foto=dict(uuid='foto',tubos=tubos,arestas=[{'tubo':u} for u in ('a','a','a2','b','c')],
                  origens_validas=['R1','R2'],
                  participantes=[dict(uuid=u,tipo='ORIGEM') for u in ('R1','R2','inválida')],
                  diagnosticos=[dict(origem='inválida',motivo='Porta ausente')],componentes=[
                      dict(uid='c1',tubos=['a','a2'],nos=['n1','n2','n3'],origens=['R1','R2'],comprimento_m=30),
                      dict(uid='c2',tubos=['b'],nos=['n4','n5'],origens=['R2'],comprimento_m=60),
                      dict(uid='c3',tubos=['c'],nos=['n6','n7'],origens=[],comprimento_m=50)])
        antes=deepcopy(foto)
        i=AlcanceOrigens(foto)
        r,_,por_origem=i.consultar('DUAS','R1','R2')
        self.assertEqual({k:v['comprimento_m'] for k,v in r.items()},{'AMBAS':30,'B':60,'NENHUMA':50})
        self.assertEqual((por_origem['R1']['pipes'],por_origem['R1']['segmentos']), (1,3))
        self.assertEqual(por_origem['R2']['nos'],5)
        self.assertEqual(i.consultar('TODAS')[0]['MULTIPLAS']['comprimento_m'],30)
        self.assertEqual(i.consultar('UMA','R1')[0]['A']['pipes'],1)
        with self.assertRaisesRegex(ValueError,'Porta ausente'):i.consultar('UMA','inválida')
        self.assertEqual(foto,antes)


class Conexoes(unittest.TestCase):
    def test_procedencia_persistida_e_sufixo_independem_do_veredito(self):
        with TemporaryDirectory() as tmp:
            arq=Path(tmp)/'projeto.gpkg'
            pg.criar_complementos(arq,'p')
            dados=dict(nome='L-25',situacao='INFORMADA',decisao='CONFIRMADA',portas=[['a',1.],['b',0.]])
            a=pg.salvar_revisao(arq,'p','CONEXAO',dados,'manual')
            b=pg.salvar_revisao(arq,'p','CONEXAO',dict(dados,decisao='SEPARADA'),a['uuid'],a['rev'])
            c=pg.salvar_revisao(arq,'p','CONEXAO',dict(dados,candidato='outro-uid'),'indicio')
            self.assertEqual((nome_conexao(a),nome_conexao(b),nome_conexao(c)),('L-25_USR','L-25_USR','L-25'))
            self.assertEqual((a['nome'],b['uuid'],procedencia(c)),('L-25','manual','INFERENCIA'))
            for r in pg.revisoes(arq,'p','manual'):self.assertEqual(r['procedencia_relacao'],'USUARIO')

    def test_seletor_alterna_previa_com_teclado_e_limpa(self):
        painel=QWidget()
        cvs=QgsMapCanvas(painel)
        crs=QgsCoordinateReferenceSystem('EPSG:31983')
        cvs.setDestinationCrs(crs)
        g1=QgsGeometry.fromWkt('LINESTRING(0 0,20 0)')
        g2=QgsGeometry.fromWkt('LINESTRING(0 5,20 5)')
        ext=cvs.extent().toString()
        antes=len(cvs.scene().items())
        d=EscolhaCartografica(painel,cvs,crs,[(.5,'a',dict(label='Rede A'),g1),(1.,'b',dict(label='Rede B'),g2)],['A','B'])
        valores=[]
        def escolher():
            valores.append(d.faixa.asGeometry().boundingBox().yMinimum())
            QTest.keyClick(d.combo,Qt.Key_Down)
            valores.append(d.faixa.asGeometry().boundingBox().yMinimum())
            d.accept()
        QTimer.singleShot(10,escolher)
        self.assertEqual(d.escolher()[1],'b')
        self.assertEqual(valores,[0.,5.])
        self.assertEqual(cvs.extent().toString(),ext)
        self.assertEqual(len(cvs.scene().items()),antes)


class Intervencoes(unittest.TestCase):
    def test_fotografia_preserva_aplicacao_e_registra_decisao_posterior(self):
        a=dict(tipo='CONEXAO',uuid='manual',rev='1',situacao='INFORMADA',decisao='CONFIRMADA',portas=[['p1',1.],['p2',0.]])
        b=dict(a,rev='2',anterior='1',decisao='SEPARADA',portas=[['p1',.8],['p2',0.]])
        c=dict(b,rev='3',anterior='2',excluido=True)
        foto=dict(uuid='e',hipotese=dict(uuid='h',rev='h1'),participantes=[a],resolucoes_conexoes={'manual':'APLICADA'},
                  unioes_por_conexao={'manual':1})
        atos=motor.historico(foto,[a,b,c])
        estados={(x['revisao'],x['acao']):x['estado'] for x in atos}
        self.assertEqual(estados['1','CONEXAO'],'APLICADA')
        self.assertEqual(estados['2','REPOSICIONAR_CONEXAO'],'CONFIRMADA')
        self.assertEqual(estados['3','CONEXAO'],'REVERTIDA')
        rev=next(x for x in atos if x['revisao']=='3' and x['acao']=='CONEXAO')
        ant=next(x for x in atos if x['revisao']=='2' and x['acao']=='CONEXAO')
        self.assertEqual(rev['reverte'],ant['uid'])
        self.assertEqual(motor.campos(rev)['WNA_MODIF'],0)

    def test_campos_tabela_historica_e_colisao_de_atributo_no_pacote(self):
        e=base.Equipamentos();e.setUp()
        e.ts[0]['atributos_originais']['WNA_ACAO']='valor do cadastro'
        p=e.previa()
        a=next(r for r in p['pipes'] if r['parte']=='a')
        h=dict(uuid='hipotese')
        a['natureza']='DIVISAO_VIRTUAL';a['segmento_anterior']='segmento anterior'
        p['manifesto']['hipotese']=h
        for fmt in ('GPKG','ESRI Shapefile'):
            with self.subTest(fmt=fmt),TemporaryDirectory() as tmp:
                arq=cadastro.exportar(p,tmp,fmt)
                ds=ogr.Open(str(arq/('cadastro_modelagem.gpkg' if fmt=='GPKG' else 'pipes.shp')))
                camada=ds.GetLayerByName('pipes')
                r=next(f for f in camada if f.GetField('WNA_MODIF')==1)
                self.assertIn(r.GetField('WNA_ACAO'),('DIVISAO_PIPE','CORRIGIR_TOPOLOGIA'))
                self.assertTrue(r.GetField('WNA_REF'))
                uid=r.GetField('WNA_REF')
                self.assertIn('valor do cadastro',[r.GetField(i) for i in range(r.GetFieldCount())])
                r=camada=ds=None
                if fmt=='GPKG':
                    with closing(sqlite3.connect(arq/'cadastro_modelagem.gpkg')) as con:
                        self.assertTrue(con.execute('SELECT uid FROM WNA_INTERVENCOES WHERE uid=?',(uid,)).fetchone())
                else:self.assertTrue((arq/'WNA_INTERVENCOES.csv').is_file())
