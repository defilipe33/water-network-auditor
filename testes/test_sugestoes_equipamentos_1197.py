"""Associações sugeridas, decisões revisáveis e materialização de nós hidráulicos."""

from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from qgis.core import (QgsCoordinateReferenceSystem, QgsCoordinateTransform, QgsCoordinateTransformContext,
                       QgsFeature, QgsGeometry, QgsPointXY, QgsVectorLayer)

import test_grafo_gis as gis
import test_modelbuilder_1192 as base
from auditoria_aplicacao import cadastro_exportavel as cadastro
from auditoria_aplicacao import gestao_modelagem as gm
from auditoria_aplicacao import modelbuilder_gis as mb
from auditoria_aplicacao import persistencia_grafo_gis as pg
from auditoria_aplicacao import sugestoes_equipamentos as sug
from auditoria_fronteiras.modelos import Cancelado


class SugestoesEquipamentos(unittest.TestCase):
    def setUp(self):
        self.rede = base.Equipamentos()
        self.rede.setUp()

    def equipamento(self, tipo, x, y=0, **atributos):
        e = self.rede.equipamento(tipo, x, **atributos)
        wkb = bytes(QgsGeometry.fromWkt(f'POINT ({x} {y})').asWkb()).hex()
        e.update(wkb=wkb, declaracoes=[], origem='origem sintética', id=f'{tipo}-{x}')
        return e

    def buscar(self, previa=None, raios=None, decisoes=None):
        return sug.analisar(previa or self.rede.previa(), raios or {'*': 2.}, decisoes or {})

    def adotar(self, p, e, plano, **campos):
        d = dict(plano, estado='CONFIRMADA', assinatura_equipamento=sug.assinatura_geometria(e), **campos)
        return gm.aplicar_associacoes(p, {'rev': 'revisão sintética', 'itens': {e['uid']: d}})

    def test_no_comum_terminal_interior_projecao_e_sem_candidato(self):
        casos = [('TCV',20,0,'NO_COMUM',2,0.), ('TCV',0,0,'TERMINAL',1,0.),
                 ('TCV',10,0,'INTERIOR',0,0.), ('TCV',5,.5,'PROJECAO',0,.5),
                 ('TCV',7,2,'PROJECAO',0,2.), ('TCV',9,3.1,None,0,None)]
        eqs = [self.equipamento(t,x,y) for t,x,y,*_ in casos]
        p = self.rede.previa()
        antes = deepcopy(p)
        achados = self.buscar(p, {'*':1., 'TCV':3.})
        for e, (_, _, _, tipo, n, d) in zip(eqs, casos):
            r = achados[e['uid']]
            self.assertEqual(r.get('tipo'), tipo)
            self.assertEqual(len(r.get('incidentes', [])), n)
            self.assertEqual((r.get('plano') or {}).get('deslocamento_m'), d)
            self.assertFalse(r.get('lote'))
            self.assertNotIn('montante', r.get('plano') or {})
        self.assertEqual(p, antes)

    def test_projecoes_quase_iguais_ramos_e_cruzamentos(self):
        paralelo = gis.linha('p',(0,2),(20,2))
        ramo = gis.linha('r',(20,0),(20,-10))
        cruzamento = gis.linha('x',(16,-2),(16,3))
        novos = [paralelo, ramo, cruzamento]
        for t in novos:
            t.update(feicao=t['uid'], categoria='PIPE', fontes=['teste'], id=t['uid'])
        self.rede.ts.extend(novos)
        self.rede.foto = base.executar(self.rede.ts, [], [])
        amb = self.equipamento('TCV',4,1)
        ram = self.equipamento('PUMP',20)
        cruz = self.equipamento('HYDRANT',16)
        achados = self.buscar(raios={'*':1.1})
        for e in (amb, cruz):
            r = achados[e['uid']]
            self.assertEqual(r['tipo'], 'AMBIGUA')
            self.assertEqual(len(r['candidatos']), 2)
            self.assertNotIn('plano', r)
        r = achados[ram['uid']]
        self.assertEqual(len(r['incidentes']), 3)
        self.assertFalse(r.get('lote'))
        self.assertIn('inequívocos', r['motivo'])

    def test_decisao_manual_declarada_rejeitada_e_conflito_de_lote(self):
        h = self.equipamento('HYDRANT',0,mb_cota=89.)
        t = self.equipamento('TANK',0,mb_cota=89.)
        r = self.equipamento('RESERVOIR',40,mb_carga=101.)
        tcv = self.equipamento('TCV',20)
        tcv['declaracoes'] = [dict(portas=[['a',1.]])]
        p = self.rede.previa()
        achados = self.buscar(p)
        self.assertFalse(achados[h['uid']]['lote'])
        self.assertFalse(achados[t['uid']]['lote'])
        self.assertTrue(achados[r['uid']]['lote'])
        self.assertEqual(achados[tcv['uid']]['estado'], 'CONFIRMADA')
        itens = {r['uid']:dict(achados[r['uid']]['plano'], estado='ALTERADA_MANUALMENTE'),
                 h['uid']:dict(equipamento=h['uid'],hidraulico='HYDRANT',estado='ASSOCIACAO_REJEITADA')}
        achados = self.buscar(p, decisoes=itens)
        self.assertNotIn('plano', achados[r['uid']])
        self.assertEqual(achados[h['uid']]['estado'], 'ASSOCIACAO_REJEITADA')

    def test_tcv_no_existente_com_identidade_propria_e_start_stop(self):
        e = self.equipamento('TCV',20,mb_cota=90.,mb_ajuste=4.,mb_estado='ABERTO')
        p = self.rede.previa()
        r = self.buscar(p)[e['uid']]
        a,b = (q['uid'] for q in p['pipes'] if q['parte'] in ('a','b'))
        adotado = self.adotar(p,e,r['plano'],montante=b,jusante=a)
        with TemporaryDirectory() as tmp:
            pacote = cadastro.exportar(adotado,tmp,'GPKG',modelbuilder=self.rede.cfg)
            m,esperados = mb.ler_pacote(pacote)
            tc = next(q for q in esperados if q['tipo']=='TCV')
            self.assertEqual(tc['uid'],e['uid'])
            self.assertFalse(any(q['tipo']=='JUNCTION' and (q['x'],q['y'])==(20.,0.) for q in esperados))
            pipe_a = next(q for q in base.linhas(pacote,'pipes.csv') if q['uid']==a)
            self.assertEqual(pipe_a['no_b'],r['no'])
            self.assertEqual((pipe_a['mb_fim'],pipe_a['mb_tipo_b']),(tc['label'],'TCV'))
            self.assertEqual(next(q for q in esperados if q['uid']==a)['no_b'],e['uid'])
            eq = base.linhas(pacote,'tcvs.csv')[0]
            self.assertEqual((eq['no_topologico'],eq['equipamento_uid']),(r['no'],e['uid']))
            from osgeo import ogr
            ds=ogr.Open(str(pacote/'cadastro_modelagem.gpkg'))
            self.assertEqual(ds.GetLayerByName('tcvs').GetNextFeature().GetField('WNA_EQUIP_UID'),e['uid'])
            ds=None
            self.assertEqual(m['vinculos_equipamentos'][0]['montante'],b)
            self.assertEqual(m['validacao_nativa'],'PENDENTE_NO_WATERGEMS')

    def test_equipamentos_intermediarios_compartilham_atributos_e_preservam_comprimento(self):
        h=self.equipamento('AIR_VALVE',5,.5,mb_cota=88.)
        r=self.equipamento('REGISTRO',10,.5,mb_estado='ABERTO')
        p=self.rede.previa()
        achados=self.buscar(p)
        adotado=p
        for e in (h,r):
            adotado=self.adotar(adotado,e,achados[e['uid']]['plano'])
        with TemporaryDirectory() as tmp:
            pacote=cadastro.exportar(adotado,tmp,'ESRI Shapefile',modelbuilder=self.rede.cfg)
            m,rs=mb.ler_pacote(pacote)
            partes=[q for q in rs if q['tipo']=='PIPE' and q['parte']=='a']
            self.assertEqual(len(partes),2)
            self.assertAlmostEqual(sum(q['comprimento_geom_m'] for q in partes),20.)
            self.assertEqual({q['gis_id'] for q in partes},{'A'})
            self.assertTrue(all(m['quantidades'][t]==1 for t in ('AIR_VALVE','REGISTRO')))

    def test_rejeicao_conserva_inventario_e_atividades_sem_nos_ficticios(self):
        e=self.equipamento('RESERVOIR',40,mb_carga=100.)
        p=self.rede.previa()
        p['operacoes']=[dict(tipo='ORIGEM',equipamento=e['uid'],portas=[['b',1.]])]
        d=dict(equipamento=e['uid'],hidraulico='RESERVOIR',estado='ASSOCIACAO_REJEITADA',
               atividade='INATIVO',nota='Origem independente da hipótese.')
        adotado=gm.aplicar_associacoes(p,dict(rev='2',itens={e['uid']:d}))
        with TemporaryDirectory() as tmp:
            pacote=cadastro.exportar(adotado,tmp,'CSV',modelbuilder=self.rede.cfg)
            m,rs=mb.ler_pacote(pacote)
            self.assertNotIn('RESERVOIR',m['quantidades'])
            inv=base.linhas(pacote,'WNA_EQUIPAMENTOS_INVENTARIO.csv')[0]
            self.assertEqual((inv['wkb'],inv['atividade'],inv['estado_associacao']),
                             (e['wkb'],'INATIVO','ASSOCIACAO_REJEITADA'))

    def test_persistencia_separada_reversao_e_geometria_equipamento_alterada(self):
        e=self.equipamento('HYDRANT',0,mb_cota=88.)
        p=self.rede.previa()
        m=p['manifesto']
        p_uid=m['projeto']
        contexto=gm.escopo(m)
        r=self.buscar(p)[e['uid']]
        a=dict(r['plano'],estado='CONFIRMADA',assinatura_equipamento=r['assinatura_equipamento'])
        with TemporaryDirectory() as tmp:
            db=Path(tmp)/'decisoes.gpkg'
            pg.criar_complementos(db,p_uid)
            pg.salvar_revisao(db,p_uid,sug.TIPO,dict(projeto_uid=p_uid,escopo=contexto,execucao=m['execucao'],
                            raios={'*':2.},itens={e['uid']:r}),gm.identidade(p_uid,contexto,sug.TIPO))
            self.assertFalse(gm.consultar(m,pg.revisoes(db,p_uid))[gm.EQUIPAMENTOS])
            u=gm.identidade(p_uid,contexto,gm.EQUIPAMENTOS)
            d=dict(projeto_uid=p_uid,escopo=contexto,itens={e['uid']:a})
            atual=pg.salvar_revisao(db,p_uid,gm.EQUIPAMENTOS,d,u)
            e2=dict(e,uid='mudou',wkb=bytes(QgsGeometry.fromWkt('POINT(0 1)').asWkb()).hex())
            p2=dict(p,equipamentos=[e2])
            aplicado=gm.aplicar_associacoes(p2,atual)['equipamentos'][0]
            self.assertEqual(aplicado['estado_associacao'],sug.INVALIDADA)
            self.assertFalse(aplicado['declaracoes'])
            pg.salvar_revisao(db,p_uid,gm.EQUIPAMENTOS,dict(d,itens={}),u,atual['rev'])
            self.assertEqual(len(pg.revisoes(db,p_uid,u)),2)
            self.assertFalse(gm.consultar(m,pg.revisoes(db,p_uid))[gm.EQUIPAMENTOS]['itens'])

    def test_parametros_invalidos_e_cancelamento(self):
        p=self.rede.previa()
        with self.assertRaises(ValueError):
            self.buscar(p,{'*':-1.})
        p['manifesto']['crs']='EPSG:4326'
        with self.assertRaisesRegex(ValueError,'projetado em metros'):
            self.buscar(p)
        with self.assertRaises(Cancelado):
            sug.analisar(self.rede.previa(),{'*':2.},{},lambda:True)

    def test_reverter_ignora_edicoes_de_outros_equipamentos(self):
        confirmado={'estado':'CONFIRMADA'}
        rejeitado={'estado':'ASSOCIACAO_REJEITADA'}
        rs=[{'itens':{'e':r,'outro':i}} for i,r in enumerate((confirmado,rejeitado,rejeitado))]
        self.assertEqual(gm.decisao_anterior(rs,'e'),confirmado)

    def test_booster_lista_referencias_para_composicao_sem_atribuir_papeis(self):
        b=self.equipamento('BOOSTER',20,1)
        pump=self.equipamento('PUMP',20)
        self.equipamento('PRV',15,6)
        r=self.buscar(raios={'BOOSTER':3.})[b['uid']]
        self.assertEqual(len(r['candidatos']),2)
        self.assertEqual([e['uid'] for e in r['equipamentos_proximos']],[pump['uid']])
        self.assertFalse(r.get('lote'))
        self.assertNotIn('composicao',r.get('plano',{}))

    def test_fonte_geografica_projetada_e_raio_independente_das_tolerancias(self):
        from auditoria_aplicacao import entradas_grafo_gis as entradas
        from auditoria_aplicacao.modelo_gis import configurar,descrever
        destino=QgsCoordinateReferenceSystem('EPSG:31983')
        ctx=QgsCoordinateTransformContext()
        linha=QgsVectorLayer('LineString?crs=EPSG:31983&field=id:string','Rede','memory')
        pt=QgsVectorLayer('Point?crs=EPSG:4326&field=id:string','Ventosas','memory')
        ll=QgsCoordinateTransform(destino,pt.crs(),ctx).transform(QgsPointXY(240010,7540002))
        for camada,wkt in ((linha,'LINESTRING(240000 7540000,240020 7540000)'),(pt,f'POINT({ll.x()} {ll.y()})')):
            f=QgsFeature(camada.fields());f.setGeometry(QgsGeometry.fromWkt(wkt));f.setAttributes(['id local'])
            self.assertTrue(camada.dataProvider().addFeatures([f])[0])
            camada.updateExtents()
        fs=[configurar(descrever(linha),'PIPE','EXISTENTE','',{'id':'id'}),
            configurar(descrever(pt),'AIR_VALVE','EXISTENTE','',{'id':'id'})]
        prep=entradas.preparar(fs,[linha,pt],destino.authid(),ctx,inventario_completo=True)
        inv=entradas.ler(prep,cadastro={})
        foto=base.executar(inv[0],[],[])
        p=cadastro.preparar(foto,inv)
        antes=deepcopy(p['manifesto'])
        e=inv[2][0]
        self.assertFalse(self.buscar(p,{'*':1.})[e['uid']]['candidatos'])
        self.assertAlmostEqual(self.buscar(p,{'AIR_VALVE':3.})[e['uid']]['plano']['deslocamento_m'],2.,places=5)
        self.assertEqual(p['manifesto'],antes)
