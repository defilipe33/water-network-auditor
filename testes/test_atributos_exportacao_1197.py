"""Atributos cadastrados e atividade numérica no pacote GIS."""

from contextlib import ExitStack
from tempfile import TemporaryDirectory
import json
import unittest

from qgis.PyQt.QtCore import QDate, QDateTime, QTime, Qt, QVariant
from qgis.core import (QgsCoordinateReferenceSystem, QgsCoordinateTransformContext, QgsFeature, QgsField,
                       QgsGeometry, QgsVectorLayer)
from osgeo import ogr

import test_modelbuilder_1192 as base
import test_modelbuilder_1196 as dados

from auditoria_aplicacao import cadastro_exportavel as cadastro
from auditoria_aplicacao import entradas_grafo_gis as entradas
from auditoria_aplicacao.modelo_gis import configurar, descrever


def rede(camada,atividade,obs,x):
    l=QgsVectorLayer('LineString?crs=EPSG:31983',camada,'memory')
    campos=[QgsField('codigo',QVariant.Int),QgsField('WNA_ATIVO',QVariant.String),
            QgsField('MB_INICIO',QVariant.String),QgsField('vistoria',QVariant.Date),
            QgsField('medido_em',QVariant.DateTime),QgsField('observacao_completa',QVariant.String),
            QgsField('codigo_sem_valor',QVariant.Int)]
    pr=l.dataProvider()
    assert pr.addAttributes(campos)
    l.updateFields()
    f=QgsFeature(l.fields())
    f.setGeometry(QgsGeometry.fromWkt(f'LINESTRING({x} 7000000,{x+20} 7000000)'))
    f.setAttributes([19,atividade,'identificador de origem',QDate(2026,1,23),
        QDateTime(QDate(2026,1,23),QTime(15,44,10),Qt.UTC),obs,None])
    assert pr.addFeatures([f])[0]
    return l


class Atributos(unittest.TestCase):
    def test_multifonte_geopackage_e_shapefile(self):
        setup=dados.Gestao()
        setup.setUp()
        torneira=setup.equipamento('HYDRANT',4,2,mb_cota=89.)
        p=setup.vincular([(torneira,'a',None,(None,None),{})])
        rotulo='descrição de operação '+('abç' * 200)
        camadas=[rede('Fonte A','texto de origem',rotulo,320000),rede('Fonte B','outro domínio','curto',320100)]
        fontes=[configurar(descrever(l),'PIPE','EXISTENTE','',{'id':'codigo'}) for l in camadas]
        contagem={}
        inv=entradas.ler(entradas.preparar(fontes,camadas,QgsCoordinateReferenceSystem('EPSG:31983').toWkt(),
                         QgsCoordinateTransformContext()),cadastro=contagem)[0]
        for alvo,origem in zip((next(r for r in p['cadastro'] if r['uid']==u) for u in ('a','b')),inv):
            alvo.update(atributos_originais=origem['atributos_originais'],origem=origem['origem'],
                        fontes=origem['fontes'],camada=origem['camada'])
        eq=next(r for r in p['cadastro'] if r['uid']==torneira['uid'])
        eq.update(origem='eq',camada='Equipamentos GIS',
                  atributos_originais=dict(eq['atributos_originais'],comentario='Equipamento preservado',chave_aux=123))
        p['manifesto']['fontes']=contagem
        perfil=dict(setup.e.cfg['perfil'],decisoes_pipes={'a':dict(original='a',atividade='INATIVO')})
        cfg=dict(setup.e.cfg,perfil=perfil)
        for fmt in ('GPKG','ESRI Shapefile'):
            with self.subTest(formato=fmt), TemporaryDirectory() as tmp, ExitStack() as recursos:
                pasta=cadastro.exportar(p,tmp,fmt,modelbuilder=cfg)
                def camada(nome):
                    arq=pasta/('cadastro_modelagem.gpkg' if fmt=='GPKG' else nome+'.shp')
                    ds=ogr.Open(str(arq))
                    self.assertIsNotNone(ds,arq)
                    recursos.callback(ds.Destroy)
                    return ds.GetLayerByName(nome)
                d=json.loads((pasta/'WNA_DICIONARIO_ATRIBUTOS.json').read_text(encoding='utf8'))['campos']
                origem=inv[0]['origem']
                campos={r['origem_campo']:r for r in d if r['camada']=='pipes' and r['origem']==origem}
                self.assertNotEqual(campos['WNA_ATIVO']['coluna'].casefold(),'wna_ativo')
                self.assertNotEqual(campos['MB_INICIO']['coluna'].casefold(),'mb_inicio')
                pipes=camada('pipes')
                rs=[r.items() for r in pipes if r['gis_id']=='A']
                self.assertEqual(len(rs),2)
                for r in rs:
                    self.assertEqual((r['WNA_ATIVO'],r['WNA_ATV_MB']),('INATIVO',0))
                    self.assertEqual(r[campos['WNA_ATIVO']['coluna']],'texto de origem')
                    self.assertEqual(r[campos['vistoria']['coluna']],'2026/01/23')
                    self.assertIsNone(r[campos['codigo_sem_valor']['coluna']])
                equip=camada('hydrants').GetNextFeature()
                eq_campo=next(r['coluna'] for r in d if r['camada']=='hydrants' and r['origem_campo']=='comentario')
                self.assertEqual(equip[eq_campo],'Equipamento preservado')
                material=campos['observacao_completa']
                if fmt=='GPKG':
                    self.assertEqual(rs[0][material['coluna']],rotulo)
                    campo=pipes.GetLayerDefn()
                    self.assertEqual(campo.GetFieldDefn(campo.GetFieldIndex(campos['medido_em']['coluna'])).GetType(),
                                     ogr.OFTDateTime)
                else:
                    self.assertTrue(all(len(pipes.GetLayerDefn().GetFieldDefn(i).GetName())<=10
                                        for i in range(pipes.GetLayerDefn().GetFieldCount())))
                    self.assertGreater(material['ocorrencias_auxiliares'],0)
                    self.assertIsNone(campos['medido_em']['coluna'])
                inv_a=next(x for x in base.linhas(pasta,'inventario_cadastral.csv') if x['uid']=='a')
                bruto=json.loads(inv_a['atributos_originais'])
                self.assertEqual(bruto['observacao_completa'],rotulo)
                self.assertTrue(bruto['medido_em'].endswith('Z'))
                self.assertIsNone(bruto['codigo_sem_valor'])
