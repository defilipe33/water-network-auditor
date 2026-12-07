"""Participação na conectividade, atividade e omissão ModelBuilder independentes."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import test_modelbuilder_1192 as base
import test_modelbuilder_1196 as dados

from auditoria_aplicacao import cadastro_exportavel as cadastro
from auditoria_aplicacao import conjuntos_modelagem as cm
from auditoria_aplicacao import gestao_modelagem as gm
from auditoria_aplicacao import modelbuilder_gis as mb
from auditoria_aplicacao import persistencia_grafo_gis as pg
from auditoria_fronteiras.entradas import digest


class Participacao(unittest.TestCase):
    def setUp(self):
        self.e=base.Equipamentos()
        self.e.setUp()

    def test_quatro_combinacoes_com_pacote_completo(self):
        p=self.e.previa()
        exemplar=p['pipes'][0]
        # Acrescenta um Pipe isolado no inventário sintético da prévia.
        p['pipes'].append(dict(exemplar,uid=digest('outro'),original='outro',gis_id='D',participacao='NAO_INCLUIDO'))
        p['pipes']=[dict(r,participacao='INCLUIDO' if r['original'] in ('a','b') else 'NAO_INCLUIDO') for r in p['pipes']]
        perfil=dict(self.e.cfg['perfil'],decisoes_pipes={
            'b':dict(original='b',exportacao='EXCLUIR',atividade='ATIVO',nota='Revisar antes de enviar'),
            'c':dict(original='c',exportacao=None,atividade='INATIVO'),
            'outro':dict(original='outro',exportacao='EXCLUIR')})
        ce=cm.compor(p,{('PIPE',r['uid']) for r in p['pipes']},nome='Todos os físicos',categoria='ATIVIDADE',
                    origem='MANUAL')
        self.assertEqual(next(r for r in gm.aplicar_perfil(p,perfil['decisoes_pipes'])['pipes']
                              if r['original']=='c')['exportacao'],'INCLUIR')
        with TemporaryDirectory() as tmp:
            caminho=cadastro.exportar(p,tmp,'GPKG',modelbuilder=dict(self.e.cfg,perfil=perfil),
                                     selecoes=[dict(ce,uuid='conjunto',rev='r')])
            m,rs=mb.ler_pacote(caminho)
            self.assertEqual({r['gis_id'] for r in rs if r['tipo']=='PIPE'},{'A','C'})
            omitidos={r['original']:r for r in base.linhas(caminho,'WNA_PIPES_OMITIDOS.csv')}
            self.assertEqual({k:r['participacao'] for k,r in omitidos.items()},{'b':'INCLUIDO','outro':'NAO_INCLUIDO'})
            self.assertEqual(omitidos['b']['justificativa_exportacao'],'Revisar antes de enviar')
            self.assertEqual(next(r for r in rs if r['gis_id']=='C')['atividade'],'INATIVO')
            self.assertFalse(m['excluidos'])
            self.assertTrue(m['incompleto'])
            self.assertEqual(sum(r['situacao_participacao']=='OMITIDO_PELO_PERFIL' for r in
                                 base.linhas(caminho,'WNA_ELEMENTO_CONJUNTO.csv') if r['conjunto_uid']=='conjunto'),2)
            self.assertEqual({r['gis_id'] for r in p['pipes']},{'A','B','C','D'})

    def test_excecao_por_segmento_e_equipamento_inventariado(self):
        setup=dados.Gestao()
        setup.setUp()
        e=setup.equipamento('REGISTRO',28,5,mb_estado='ABERTO')
        p=setup.vincular([(e,'b',None,(None,None),{})])
        b=next(q for q in p['pipes'] if q['parte']=='b')
        sub=dict(b,uid='descendente',fim=.5)
        rest=dict(b,uid='restante',inicio=.5)
        p1=dict(p,pipes=[sub,rest])
        regras={'b':dict(original='b',exportacao='EXCLUIR'),
                'restante':dict(original='b',parte='b',intervalo=[.5,1.],exportacao='INCLUIR',atividade='ATIVO')}
        d=gm.aplicar_perfil(p1,regras)
        self.assertEqual([(r['exportacao'],r['atividade']) for r in d['pipes']],
                         [('EXCLUIR',sub['atividade']),('INCLUIR','ATIVO')])
        perfil=self.e.cfg['perfil']
        cfg=dict(self.e.cfg,perfil=dict(perfil,tipos=[*perfil['tipos'],'REGISTRO'],decisoes_pipes={'b':regras['b']}))
        ps,m=cadastro.validar_modelbuilder(p,cfg)
        self.assertNotIn('REGISTRO',m['quantidades'])
        self.assertEqual(m['inventario_equipamentos'][0]['situacao'],'ASSOCIADO_PENDENTE')
        self.assertTrue(any('suporte topológico' in r['motivo'] for r in ps))

    def test_revisoes_de_perfis_independentes_e_reversao(self):
        with TemporaryDirectory() as tmp:
            b=Path(tmp)/'complementos.gpkg'
            pg.criar_complementos(b,'projeto')
            a1=pg.salvar_revisao(b,'projeto','MODELBUILDER_PERFIL',dict(self.e.cfg['perfil'],decisoes_pipes={
                'a':dict(original='a',atividade='INATIVO',exportacao='EXCLUIR')}))
            b1=pg.salvar_revisao(b,'projeto','MODELBUILDER_PERFIL',dict(self.e.cfg['perfil'],decisoes_pipes={
                'a':dict(original='a',atividade='ATIVO',exportacao='INCLUIR')}))
            a2=pg.salvar_revisao(b,'projeto','MODELBUILDER_PERFIL',dict(a1,decisoes_pipes={}),a1['uuid'],a1['rev'])
            atuais=pg.vigentes(b,'projeto')
            self.assertEqual(atuais[b1['uuid']]['decisoes_pipes']['a']['atividade'],'ATIVO')
            self.assertEqual(atuais[a2['uuid']]['decisoes_pipes'],{})
            self.assertEqual(pg.revisoes(b,'projeto',a1['uuid'])[0]['decisoes_pipes'],a1['decisoes_pipes'])
