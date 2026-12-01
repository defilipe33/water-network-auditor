"""Ensaios de busca, classificação e rastreabilidade de conflitos topológicos."""

from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
import unittest
from unittest.mock import patch

from qgis.core import QgsGeometry

import test_grafo_gis as gis
from test_modelbuilder_1193 import linhas, relacoes
from auditoria_aplicacao import correcao_modelbuilder as fila
from auditoria_aplicacao import persistencia_grafo_gis as pg
from auditoria_aplicacao import resolver_conexoes_modelbuilder as resolver
from auditoria_aplicacao import simulador_conexoes_modelbuilder as motor
from auditoria_aplicacao.topologia_derivada import preparar as materializar


def quatro():
    tubos=linhas()
    extra=gis.linha('a',(10.063,0),(9,5))
    tubos.append(dict(tubos[0],**{k:v for k,v in extra.items() if k not in tubos[0]},
                      uid='a',id='a',feicao='a',geom=extra['geom']))
    rel=relacoes(3)
    rel[1]['portas']=[['tronco',.5],['tronco',.500715625],['c',0.]]
    rel.append(dict(rel[-1],uuid='c3',rev='r3',portas=[['tronco',.50315],['a',0.]]))
    return tubos,rel


class Busca(unittest.TestCase):
    def montar(self,tubos,rels,*,junctions=(),origens=(),**config):
        self.rels=rels
        self.tubos=tubos
        self.parametros=dict(tolerancia=.20,estrategia='COMBINAR',inferir_proximas=False,limite_mm=200.)
        self.parametros.update(config)
        self.junctions=junctions
        self.origens=origens
        self.foto=self.executar(self.parametros,[*rels,*origens])
        self.pipe=next(p for p in materializar(self.foto)[0] if p['no_a']==p['no_b'])
        self.analise=resolver.investigar(self.foto,self.pipe,rels)

    def executar(self,parametros,participantes,parar=None,registrar=False):
        g=gis.construir(self.tubos,self.junctions,conexoes=[r for r in participantes if r['tipo']=='CONEXAO'],
            origens=[r for r in participantes if r['tipo']=='ORIGEM'],cancelar=parar,registrar_unioes=registrar,**parametros)
        return dict(g,participantes=participantes,parametros=parametros,crs='EPSG:31983',uuid='foto')

    def buscar(self,**kw):
        return motor.buscar(self.foto,self.analise,self.pipe,[],self.executar,**kw)

    def test_duas_ligacoes_preserva_hipotese_e_testemunha_inferencia(self):
        self.montar(linhas(),relacoes(),inferir_proximas=True)
        congelada=deepcopy(self.foto)
        busca=self.buscar()
        self.assertTrue(busca['reproduziu'])
        self.assertFalse(busca['limitada'])
        self.assertEqual({x[2] for x in busca['cadeia']},{'INFERENCIA_EXTREMIDADES','RELACAO_EXPLICITA'})
        linhas_por_nome={r['nome']:r for r in busca['alternativas']}
        self.assertEqual(linhas_por_nome['Manter configuração atual']['situacao'],motor.INCONSISTENTE)
        for k in ('A','B'):
            self.assertEqual(linhas_por_nome['Manter somente '+k]['situacao'],motor.VALIDA)
        self.assertEqual(self.foto,congelada)
        self.assertFalse(any(resolver.REJEITAR in r['escolhas'].values() for r in busca['alternativas']))

    def test_quatro_ligacoes_singles_combinacoes_e_ranking_preservam_acesso(self):
        ts,rs=quatro()
        origem=dict(uuid='reservatorio',rev='rv',tipo='ORIGEM',portas=[['tronco',0.]])
        self.montar(ts,rs,origens=[origem])
        busca=self.buscar(limite=64)
        resultados={r['nome']:r for r in busca['alternativas']}
        self.assertTrue(all(f'Manter somente {ch}' in resultados for ch in 'ABCD'))
        b=next(r for r in resultados.values() if r['nome'].startswith('Manter somente ') and r.get('mantidas')==['c1'])
        d=next(r for r in resultados.values() if r['nome'].startswith('Manter somente ') and r.get('mantidas')==['c3'])
        self.assertEqual(b['situacao'],motor.INCONSISTENTE)
        self.assertEqual(d['situacao'],motor.VALIDA)
        self.assertEqual(resultados['Deixar fora todas as elegíveis']['situacao'],motor.VALIDA)
        self.assertTrue(any(r['situacao']==motor.VALIDA and len(r['mantidas'])==2 for r in resultados.values()))
        melhor=busca['alternativas'][0]
        self.assertEqual(melhor['situacao'],motor.VALIDA)
        self.assertEqual(set(melhor['mantidas']),{'c0','c2','c3'})
        self.assertLess(melhor['medidas']['perda_m'],d['medidas']['perda_m'])
        self.assertEqual(melhor['verificadas'],['c1'])
        self.assertIn('verificada',melhor['mensagem'])
        self.assertIn('reservatorio',self.foto['origens_validas'])

    def test_junction_e_agrupamento_sem_relacao_explicita(self):
        tubo=dict(linhas()[0],geom=QgsGeometry.fromWkt('LINESTRING (0 0, 0.12 0)'))
        for junctions,config,motivo in (
            ([],dict(inferir_proximas=True),'INFERENCIA_EXTREMIDADES'),
            ([dict(uid='j',geom=QgsGeometry.fromWkt('POINT (0.06 0)'))],dict(estrategia='CADASTRADAS'),
             'JUNCTION_CADASTRADA'),
        ):
            with self.subTest(motivo=motivo):
                self.montar([tubo],[],junctions=junctions,**config)
                busca=self.buscar()
                self.assertEqual({x[2] for x in busca['cadeia']},{motivo})
                self.assertFalse(any(r['situacao']==motor.VALIDA for r in busca['alternativas']))
                self.assertTrue(any(r.get('diagnostico') and 'elimina' in r['mensagem'] and r['situacao']==motor.INDETERMINADA
                                    for r in busca['alternativas']))

    def test_referencia_alterada_permanece_protegida_e_equivalencia_e_testada(self):
        rs=relacoes()
        dup=dict(rs[0],uuid='dup',rev='rdup')
        erro=dict(rs[0],uuid='antiga',rev='old',portas=[['tronco',.5],['parte-ausente',0.]])
        self.montar(linhas(),[*rs,dup,erro],inferir_proximas=True)
        busca=self.buscar(limite=56)
        self.assertEqual(busca['protegidas'],1)
        self.assertTrue(any(r['consolidar'] for r in busca['alternativas']))
        self.assertTrue(all(r['escolhas']['antiga']==resolver.PRESERVAR for r in busca['alternativas']))
        self.assertTrue(any(d['tipo']=='EXATA' for d in self.analise['duplicatas']))

    def test_candidata_mesmos_pipes_pode_ser_reposicionada(self):
        rs=relacoes()
        self.montar(linhas(),rs,inferir_proximas=True)
        self.foto['diagnosticos'].append(dict(tipo='CONEXAO_T',uid='projecao',portas=[['tronco',.5],['c',0.]]))
        busca=self.buscar()
        r=next(r for r in busca['alternativas'] if 'Reposicionar B' in r['nome'])
        self.assertEqual(r['edicoes'],{'c1':[['tronco',.5],['c',0.]]})
        self.assertEqual(r['situacao'],motor.VALIDA)

    def test_busca_limitada_cancelamento_e_fotografia_incompativel(self):
        rs=relacoes()+[dict(relacoes()[0],uuid=str(i),rev=f'e{i}') for i in range(9)]
        self.montar(linhas(),rs,inferir_proximas=True)
        b=self.buscar(limite=3)
        self.assertEqual(b['simulacoes'],3)
        self.assertTrue(b['limitada'])
        self.assertEqual(b['motivo'],'limite de simulações')
        self.assertEqual(b['alternativas'][-1]['situacao'],motor.INTERROMPIDA)
        e=Event()
        b=self.buscar(cancelar=e.is_set,etapa=lambda *_:e.set())
        self.assertEqual(b['motivo'],'cancelamento')
        self.assertEqual(b['alternativas'][0]['situacao'],motor.INTERROMPIDA)
        with patch.object(motor,'monotonic',side_effect=[0,10]):
            self.assertEqual(self.buscar(segundos=1)['motivo'],'limite de tempo')
        self.foto['arestas'][0]['b']='fotografia incompatível'
        b=self.buscar()
        self.assertFalse(b['reproduziu'])
        self.assertFalse(any(r['situacao']==motor.VALIDA for r in b['alternativas']))

    def test_proposta_e_transacional_e_reabre_com_validacao(self):
        with TemporaryDirectory() as t:
            base=Path(t)/'projeto.gpkg'
            pg.criar_complementos(base,'projeto')
            rs=[pg.salvar_revisao(base,'projeto','CONEXAO',r) for r in relacoes()]
            h=pg.salvar_revisao(base,'projeto','HIPOTESE',dict(nome='Hipótese de referência',formato=2,
                    projeto_uid='projeto',vinculos={r['uuid']:r['rev'] for r in rs},selecionados=[r['uuid'] for r in rs]))
            self.montar(linhas(),rs,inferir_proximas=True)
            antes=base.read_bytes()
            proposta=self.buscar()['alternativas'][0]
            self.assertEqual(proposta['situacao'],motor.VALIDA)
            self.assertEqual(antes,base.read_bytes())
            plano=resolver.planejar(self.foto,self.analise,proposta['escolhas'],edicoes=proposta['edicoes'],
                consolidar=proposta['consolidar'])
            self.assertTrue(plano['operacoes'])
            d0=dict(topologia_uid='foto',elemento_uid=self.pipe['uid'],projeto_uid='projeto',estado='APLICADA',
                codigo='MESMO_NO_PONTAS_DISTINTAS',diagnostico=dict(parte='tronco'))
            d=pg.salvar_resolucao_modelbuilder(base,'projeto',h,d0,plano,'correcao',None)
            vigentes=pg.vigentes(base,'projeto')
            nova=vigentes[d['nova_hipotese']['uuid']]
            self.assertEqual(h,vigentes[h['uuid']])
            self.assertEqual(len(pg.revisoes(base,'projeto',tipo='CONEXAO')),2)
            foto=self.executar(self.parametros,[vigentes[u] for u in nova['selecionados']])
            foto.update(uuid='derivada',hipotese=nova)
            criticas=[r for r in motor.referencia(foto,.001,None).values() if r['gravidade']=='CRITICA']
            self.assertEqual(fila.estado_em_validacao(d,foto,criticas,
                             {'tronco'},True),'VALIDADA')
            with self.assertRaisesRegex(ValueError,'já foi aplicada'):
                pg.salvar_resolucao_modelbuilder(base,'projeto',h,d0,plano,'correcao',d['rev'])

    def test_nova_critica_em_outro_pipe_impede_recomendacao(self):
        ts,rs=quatro()
        curta=dict(ts[0],uid='curta',id='curta',feicao='curta',geom=QgsGeometry.fromWkt('LINESTRING(10 0,10.02 0)'))
        nova=dict(rs[0],uuid='c4',rev='r4',portas=[['tronco',.502],['curta',0.],['curta',1.]])
        self.montar([*ts,curta],rs)
        self.analise=resolver.investigar(self.foto,self.pipe,[*rs,nova])
        op={'c1':resolver.EXCLUIR,'c4':resolver.MANTER}
        escolhas={x['registro']['uuid']:op.get(x['registro']['uuid'],resolver.PRESERVAR) for x in self.analise['ligacoes']}
        plano=resolver.planejar(self.foto,self.analise,escolhas)
        depois=self.executar(self.parametros,plano['participantes'])
        r=motor.avaliar(self.foto,depois,self.analise,self.pipe,plano,[],motor.referencia(self.foto,.001,None),.001)
        self.assertEqual(r['situacao'],motor.INCONSISTENTE)
        self.assertFalse(r['restantes'])
        self.assertEqual([p['parte'] for p in r['novas']],['curta'])
