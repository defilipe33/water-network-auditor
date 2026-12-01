"""Regressões de diagnóstico ampliado, exceções e legibilidade."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from qgis.core import QgsGeometry
from qgis.PyQt.QtTest import QTest

import test_modelbuilder_1194 as ensaio
from test_modelbuilder_1193 import linhas, relacoes
from auditoria_aplicacao import persistencia_grafo_gis as pg
from auditoria_aplicacao import resolver_conexoes_modelbuilder as resolver
from auditoria_aplicacao import simulador_conexoes_modelbuilder as motor
from auditoria_aplicacao.simulador_conexoes_modelbuilder_ui import TabelaSolucoes


class Diagnostico(unittest.TestCase):
    def setUp(self):
        self.b=ensaio.Busca()

    def test_protegidas_por_referencia_revisao_e_separacao_com_cadeia(self):
        rs=relacoes()
        invalida=dict(rs[0],uuid='mudou',rev='antiga',portas=[['tronco',.5],['parte-ausente',0.]])
        separada=dict(rs[0],uuid='separada',decisao='SEPARADA')
        self.b.montar(linhas(),rs,inferir_proximas=True)
        vigentes=[dict(rs[0],rev='vigente'),rs[1],invalida,separada]
        self.b.analise=resolver.investigar(self.b.foto,self.b.pipe,vigentes)
        dados=self.b.buscar(limite=1)
        p={r['uuid']:r for r in dados['protecao']}
        self.assertEqual(p['c0']['motivos'],['Revisão divergente'])
        self.assertTrue(p['c0']['cadeia'])
        self.assertIn('Referência geométrica alterada',p['mudou']['motivos'])
        self.assertIn('Separação registrada',p['separada']['motivos'])
        self.assertEqual(dados['elegiveis'],1)
        self.assertEqual(dados['concluidas'],1)
        self.assertFalse(dados['exaustiva'])

    def test_segunda_busca_local_na_inferencia_e_na_junction(self):
        curto=dict(linhas()[0],geom=QgsGeometry.fromWkt('LINESTRING (0 0,0.12 0)'))
        j=dict(uid='j',geom=QgsGeometry.fromWkt('POINT(0.06 0)'))
        for config in (dict(inferir_proximas=True),dict(junctions=[j],estrategia='CADASTRADAS')):
            with self.subTest(config=tuple(config)):
                self.b.montar([curto],[],**config)
                base=self.b.buscar()
                self.assertFalse(any(motor.aplicavel(r) for r in base['alternativas']))
                self.assertTrue(base['unioes_no'])
                dados=self.b.buscar(investigar=True)
                r=next(r for r in dados['alternativas'] if motor.aplicavel(r))
                self.assertTrue(r['local'])
                self.assertEqual(r['separacao'],(('tronco',0.),('tronco',1.)))
                self.assertFalse(r['novas'])
                self.assertFalse(dados['exaustiva'])

    def test_excecao_derivada_preserva_fotografia_e_utiliza_mesma_tolerancia(self):
        curto=dict(linhas()[0],geom=QgsGeometry.fromWkt('LINESTRING (0 0,0.12 0)'))
        self.b.montar([curto],[],inferir_proximas=True)
        proposta=next(r for r in self.b.buscar(investigar=True)['alternativas'] if motor.aplicavel(r))
        plano=resolver.planejar(self.b.foto,self.b.analise,proposta['escolhas'],separacao=proposta['separacao'])
        with TemporaryDirectory() as temp:
            p=Path(temp)/'complementos.gpkg'
            pg.criar_complementos(p,'projeto')
            h=pg.salvar_revisao(p,'projeto','HIPOTESE',dict(nome='Hipótese',formato=2,projeto_uid='projeto',vinculos={},
                                selecionados=[],configuracao={'parametros':self.b.parametros}))
            campos=dict(topologia_uid='foto',elemento_uid=self.b.pipe['uid'],projeto_uid='projeto',estado='APLICADA',
                        codigo='MESMO_NO_PONTAS_DISTINTAS',diagnostico=dict(parte='tronco'))
            d=pg.salvar_resolucao_modelbuilder(p,'projeto',h,campos,plano,'correcao',None)
            reg=pg.vigentes(p,'projeto')
            atual=reg[d['nova_hipotese']['uuid']]
            self.assertEqual(reg[h['uuid']],h)
            self.assertEqual(atual['configuracao'],h['configuracao'])
            regra=reg[atual['selecionados'][0]]
            self.assertTrue(regra['excecao_agrupamento'])
            resultado=self.b.executar(self.b.parametros,[regra])
            self.assertFalse(any(e['a']==e['b'] for e in resultado['arestas']))
            self.assertTrue(any(e['a']==e['b'] for e in self.b.foto['arestas']))

    def test_elimina_local_mas_abre_duas_criticas_em_outros_pipes(self):
        ts,rs=ensaio.quatro()
        for i in range(2):
            u=f'curta{i}'
            ts.append(dict(ts[0],uid=u,id=u,feicao=u,geom=QgsGeometry.fromWkt(f'LINESTRING (10 0,10.0{i+3} 0)')))
        novos=[dict(rs[0],uuid=f'alterar{i}',rev=f'e{i}',portas=[['tronco',.502],[f'curta{i}',0.],[f'curta{i}',1.]])
               for i in range(2)]
        self.b.montar(ts,rs)
        self.b.analise=resolver.investigar(self.b.foto,self.b.pipe,[*rs,*novos])
        r=self.b.buscar(investigar=True,revisadas={
            'c1':resolver.EXCLUIR,'alterar0':resolver.MANTER,'alterar1':resolver.MANTER})
        candidata=next(x for x in r['alternativas'] if 'revisões explícitas' in x['nome'])
        self.assertFalse(candidata['restantes'])
        self.assertEqual({p['parte'] for p in candidata['novas']},{'curta0','curta1'})
        self.assertFalse(motor.aplicavel(candidata))

    def test_impacto_em_dezenas_de_pipes_e_componentes_e_quantificado(self):
        modelo=linhas()[0]
        ts=[dict(modelo,geom=QgsGeometry.fromWkt('LINESTRING (0 0,0.12 0)'))]
        for i in range(35):
            u=f'ramo{i:02d}'
            ts.append(dict(modelo,uid=u,id=u,feicao=u,geom=QgsGeometry.fromWkt(f'LINESTRING (0.06 0,{i+2} 20)')))
        self.b.montar(ts,[],inferir_proximas=True)
        r=next(x for x in self.b.buscar(investigar=True)['alternativas'] if motor.aplicavel(x))
        self.assertGreaterEqual(r['medidas']['pipes'],35)
        self.assertGreater(r['medidas']['separados'],0)
        self.assertGreater(len(r['impacto']['componentes_depois']),1)

    def test_solucao_com_perda_de_todas_as_origens_requer_revisao(self):
        ts,rs=ensaio.quatro()
        fonte=dict(uuid='origem',rev='r',tipo='ORIGEM',portas=[['tronco',0.]])
        self.b.montar(ts,rs,origens=[fonte])
        rs=self.b.buscar()['alternativas']
        d=next(r for r in rs if r.get('mantidas')==['c3'])
        self.assertTrue(motor.passivel_de_revisao(d))
        self.assertFalse(motor.aplicavel(d))
        self.assertIn('todas as origens cadastradas',d['mensagem'])


class Legibilidade(unittest.TestCase):
    def test_justificativa_quebra_linhas_e_recalcula_altura_sem_perder_texto(self):
        t=TabelaSolucoes()
        t.colunas(tuple(str(i) for i in range(8))+('Justificativa',))
        texto='Resolve o trecho mas interfere em várias ligações verificadas, equipamentos vinculados e componentes adicionais.'
        t.inserir(('A',)*8+(texto,))
        t.resize(900,300)
        t.show()
        self.addCleanup(t.close)
        t.setColumnWidth(8,200)
        t.agendar_altura()
        QTest.qWait(80)
        h=t.rowHeight(0)
        self.assertGreater(h,2*t.fontMetrics().height())
        self.assertLessEqual(h,4*t.fontMetrics().lineSpacing()+12)
        t.resize(1100,400)
        t.setColumnWidth(8,650)
        QTest.qWait(100)
        self.assertLess(t.rowHeight(0),h)
        self.assertEqual(t.item(0,8).toolTip(),texto)
