"""Regressões de gestão de Pipes, equipamentos deslocados e microsegmentos."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from qgis.core import QgsCoordinateReferenceSystem, QgsCoordinateTransformContext, QgsGeometry

import test_modelbuilder_1192 as base
import test_modelbuilder_1194 as conflitos
from auditoria_aplicacao import cadastro_exportavel as cadastro
from auditoria_aplicacao import correcao_modelbuilder as correcao
from auditoria_aplicacao import gestao_modelagem as gm
from auditoria_aplicacao import modelbuilder_gis as mb
from auditoria_aplicacao import persistencia_grafo_gis as pg
from auditoria_aplicacao.executar_grafo_gis import executar


class Gestao(unittest.TestCase):
    def setUp(self):
        self.e=base.Equipamentos()
        self.e.setUp()

    def vincular(self,equipos):
        p=self.e.previa()
        adocoes={}
        for e,parte,fracao,orientacao,extra in equipos:
            receptor=next(q for q in p['pipes'] if q['parte']==parte)
            a=gm.posicionar(p,e,receptor,posicao=fracao)
            a.update(hidraulico=e['categoria'],montante=orientacao[0],jusante=orientacao[1],**extra)
            adocoes[e['uid']]=a
        return gm.aplicar_associacoes(p,dict(itens=adocoes,rev='posicoes'))

    def equipamento(self,t,x,y,**atributos):
        e=self.e.equipamento(t,x,**atributos)
        e.update(wkb=bytes(QgsGeometry.fromWkt(f'POINT ({x} {y})').asWkb()).hex(),declaracoes=[])
        return e

    def test_associacoes_deslocadas_divisoes_distintas_e_registro_sem_corte(self):
        tcv=self.equipamento('TCV',4,3,mb_cota=88.,mb_ajuste=4.,mb_estado='ABERTO')
        prv=self.equipamento('PRV',9,-6,mb_cota=89.,mb_ajuste=10.,mb_estado='ABERTO')
        ar=self.equipamento('AIR_VALVE',14,3,mb_cota=91.)
        h=self.equipamento('HYDRANT',15,4,mb_cota=90.)
        isolamento=self.equipamento('REGISTRO',31,6,mb_estado='FECHADO')
        p=self.vincular([(tcv,'a',None,('PORTA_A','PORTA_B'),{}),(prv,'a',.45,('PORTA_B','PORTA_A'),{}),
                        (ar,'a',None,(None,None),{}),(h,'a',.8,(None,None),{}),
                        (isolamento,'b',None,(None,None),{})])
        self.assertAlmostEqual(p['equipamentos'][0]['associacao_modelagem']['deslocamento_m'],3.)
        self.assertEqual(p['equipamentos'][0]['wkb_original'],tcv['wkb'])
        with TemporaryDirectory() as t:
            saida=cadastro.exportar(p,t,'GPKG',modelbuilder=self.e.cfg)
            m,esperado=mb.ler_pacote(saida)
            for tipo in ('TCV','PRV','AIR_VALVE','HYDRANT','REGISTRO'):
                self.assertEqual(m['quantidades'][tipo],1)
            pipes=[r for r in esperado if r['tipo']=='PIPE']
            self.assertEqual(len([r for r in pipes if r['parte']=='a']),5)
            self.assertEqual(len([r for r in pipes if r['parte']=='b']),1)
            self.assertAlmostEqual(sum(float(r['comprimento_geom_m']) for r in pipes if r['parte']=='a'),20.)
            inv=base.linhas(saida,'WNA_EQUIPAMENTOS_INVENTARIO.csv')
            self.assertEqual(next(r for r in inv if r['categoria']=='TCV')['wkb'],tcv['wkb'])
            ts=base.linhas(saida,'pipes.csv')
            self.assertIn('TCV',{r['mb_tipo_a'] for r in ts}|{r['mb_tipo_b'] for r in ts})
            disp=base.linhas(saida,'isolation_valves.csv')[0]
            self.assertEqual(disp['mb_pipe'],next(r['WNA_LABEL'] for r in ts if r['gis_id']=='B'))

    def test_bomba_orientada_booster_declarado_e_booster_pendente(self):
        bomba=self.equipamento('PUMP',20,9,mb_cota=85.,mb_def='CURVA',mb_estado='ABERTO')
        eq_b=self.equipamento('BOOSTER',24,12)
        pend=self.equipamento('BOOSTER',28,12)
        p=self.e.previa()
        a,b=(next(r for r in p['pipes'] if r['parte']==k)['uid'] for k in ('a','b'))
        no=next(r for r in p['nos'] if r['xy']==[20.,0.])['uid']
        d=dict(bombas=[no],pipes=[a,b],succao=b,recalque=a,nos=[],dispositivos=[])
        p=self.vincular([(bomba,'a',1.,(b,a),{}),(eq_b,'b',.2,(None,None),{'composicao':d}),
                        (pend,'b',.4,(None,None),{})])
        ps,m=cadastro.validar_modelbuilder(p,self.e.cfg)
        self.assertEqual(m['quantidades']['PUMP'],1)
        self.assertEqual(m['vinculos_equipamentos'][0]['montante'],b)
        self.assertEqual(m['vinculos_equipamentos'][0]['jusante'],a)
        self.assertEqual({r['uid']:r['situacao'] for r in m['composicoes_booster']},
            {eq_b['uid']:'COMPONENTES_REFERENCIADOS',pend['uid']:'COMPOSICAO_PENDENTE'})
        self.assertTrue(any(r.get('uid')==pend['uid'] for r in ps))

    def test_tipo_sem_orientacao_e_referencia_ausente_ficam_no_inventario(self):
        prv=self.equipamento('PRV',5,2,mb_cota=89.,mb_ajuste=10.,mb_estado='ABERTO')
        p=self.vincular([(prv,'a',None,(None,None),{})])
        _,m=cadastro.validar_modelbuilder(p,self.e.cfg)
        self.assertEqual(m['inventario_equipamentos'][0]['situacao'],'ASSOCIADO_PENDENTE')
        self.assertNotIn('PRV',m['quantidades'])
        p['equipamentos'][0]['associacao_invalida']='A referência da associação mudou.'
        ps,m=cadastro.validar_modelbuilder(p,self.e.cfg)
        self.assertTrue(any(r['motivo']=='A referência da associação mudou.' for r in ps))

    def test_atividade_funcao_heranca_e_excecao_no_segmento(self):
        h=self.equipamento('HYDRANT',10,4,mb_cota=90.)
        p=self.vincular([(h,'a',None,(None,None),{})])
        r=dict(rev='uso1',itens={'a':dict(original='a',funcao='ADUCAO',atividade='ATIVO',participacao='MANTER'),
                              'c':dict(original='c',funcao='DISTRIBUICAO',atividade='INATIVO',participacao='EXCLUIR')})
        p=gm.classificar(p,r)
        self.assertEqual(len(list(gm.selecoes_de_uso(p))),4)
        with TemporaryDirectory() as t:
            saida=cadastro.exportar(p,t,'ESRI Shapefile',modelbuilder=self.e.cfg)
            registros=base.linhas(saida,'pipes.csv')
            aducao=[x for x in registros if x['gis_id']=='A']
            self.assertEqual(len(aducao),2)
            self.assertTrue(all(x['funcao']=='ADUCAO' and x['atividade']=='ATIVO' for x in aducao))
            c=next(x for x in registros if x['gis_id']=='C')
            self.assertEqual((c['atividade'],c['participacao_pretendida']),('INATIVO','EXCLUIR'))
            self.assertEqual(len(base.linhas(saida,'WNA_CONJUNTOS.csv')),4)
        a=next(p for p in p['pipes'] if p['original']=='a')
        d=dict(a,uid='metade',inicio=.5)
        r['itens']['metade']=dict(original='a',parte=a['parte'],intervalo=[.5,1.],funcao='RECALQUE',
                                  atividade='A_DEFINIR',participacao='MANTER')
        self.assertEqual(gm.classificar(dict(p,pipes=[a,d]),r)['pipes'][1]['funcao'],'RECALQUE')

    def test_exclusao_gis_derivada_mantem_pipe_no_cadastro_completo_e_historico(self):
        p=self.e.previa()
        for t in self.e.ts:t['origem_id']='id'
        inv=(self.e.ts,[],[],[],[])
        h=dict(uuid='pai',rev='rev',nome='Referência',assinatura_inventario='assinatura',
               configuracao=dict(parametros={},fontes=[dict(uid='redes',categoria='PIPE')]))
        d=gm.hipoteses_de_uso(h,p,{'a':dict(original='a',participacao='EXCLUIR')})
        crs=QgsCoordinateReferenceSystem('EPSG:31983')
        f=executar(([],crs,QgsCoordinateTransformContext(),{}),dict(projeto_uid='projeto',hipotese=d),
                   d['configuracao']['parametros'],[],inventario=inv)
        self.assertEqual({e['tubo'] for e in f['arestas']},{'b','c'})
        p2=cadastro.preparar(f,inv)
        a=next(r for r in p2['pipes'] if r['original']=='a')
        self.assertEqual(a['participacao'],'NAO_INCLUIDO')
        self.assertEqual(h['configuracao']['parametros'],{})
        self.assertEqual(len(inv[0]),3)

    def test_revisoes_removem_e_restauram_sem_apagar_original(self):
        with TemporaryDirectory() as t:
            b=Path(t)/'grafo.gpkg'
            pg.criar_complementos(b,'p')
            u=gm.identidade('p','h',gm.USO)
            d=dict(projeto_uid='p',escopo='h',itens={'x':dict(original='x',funcao='ADUCAO',
                                                           atividade='ATIVO',participacao='MANTER')})
            a=pg.salvar_revisao(b,'p',gm.USO,d,u)
            b1=pg.salvar_revisao(b,'p',gm.USO,dict(d,itens={}),u,a['rev'])
            pg.salvar_revisao(b,'p',gm.USO,d,u,b1['rev'])
            hs=pg.revisoes(b,'p')
            self.assertEqual(len(hs),3)
            m=dict(hipotese=dict(uuid='h'))
            self.assertEqual(gm.consultar(m,hs)[gm.USO]['itens'],a['itens'])


class Microsegmento(unittest.TestCase):
    def test_materializacao_preserva_anel_topologico_sem_remover_pipe(self):
        g=conflitos.Busca()
        ts,rs=conflitos.quatro()
        g.montar(ts,rs)
        p=g.pipe
        f=dict(g.foto,projeto_uid='p')
        inv=(ts,[],[],[],[])
        previa=cadastro.preparar(f,inv)
        nos={r['uid']:r for r in previa['nos']}
        self.assertEqual(p['natureza'],'DIVISAO_VIRTUAL')
        with self.assertRaisesRegex(ValueError,'tolerância'):
            correcao.microsegmento(p,nos,.001,.2)
        plano=correcao.microsegmento(p,nos,.020,.2)
        self.assertAlmostEqual(sum(r['comprimento_m'] for r in plano['segmentos']),p['comprimento_m'])
        self.assertEqual(plano['segmentos'][0]['no_a'],plano['segmentos'][1]['no_b'])
        self.assertNotEqual(plano['segmentos'][0]['no_a'],plano['segmentos'][0]['no_b'])
        cfg=dict(perfil=base.perfil(),escopo='COMPLETO',tolerancia_m=.020,
                 correcoes={p['uid']:dict(plano,estado='APLICADA')})
        ps,m=cadastro.validar_modelbuilder(previa,cfg)
        self.assertFalse(m['excluidos'])
        self.assertTrue(any(r.get('codigo')=='MICROSEGMENTO_MATERIALIZADO' for r in ps))
        self.assertTrue(any(r['a']==r['b'] for r in f['arestas']))
