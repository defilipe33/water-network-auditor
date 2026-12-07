"""Regressões da marcação, das revisões e da captura cartográfica da 1.19.7."""

import unittest
from unittest.mock import patch

from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtTest import QTest
from qgis.PyQt.QtWidgets import QMessageBox
from qgis.core import QgsProject, QgsRectangle

from test_auditoria_fronteiras import camada
from test_grafo_gis import tubo
import test_grafo_gis as etapa2

from auditoria_aplicacao import persistencia_grafo_gis as pg
from auditoria_aplicacao.conferencia_conexoes_gis import ConferenciaConexoes
from auditoria_aplicacao.grafo_gis import construir


def relacao(u, a, b, decisao='CONFIRMADA', **outros):
    return dict(uuid=u, rev='r'+u, tipo='CONEXAO', situacao='INFORMADA', portas=[a,b], decisao=decisao, **outros)


class Evidencia(unittest.TestCase):
    def test_aplicacao_com_e_sem_queda_no_numero_de_componentes(self):
        rede=[tubo('a','LINESTRING(0 0,10 0)'),tubo('b','LINESTRING(20 0,30 0)'),
              tubo('c','LINESTRING(30 0,40 0)')]
        rs=[relacao('primeira',('a',1),('b',0)),relacao('segunda',('a',1),('c',1))]
        antes=construir(rede)
        d=construir(rede,conexoes=rs)
        self.assertEqual((len(antes['componentes']),len(d['componentes'])),(2,1))
        self.assertEqual(d['unioes_por_conexao'],{'primeira':1,'segunda':0})
        c=ConferenciaConexoes(dict(d,participantes=rs))
        self.assertEqual(c.estado(rs[0]),('APLICADA','APLICADA'))
        self.assertEqual(c.estado(dict(rs[0],rev='r2')),('REVISAO_ANTERIOR','APLICADA'))
        self.assertEqual(len(set(c.nos(rs[0]))),1)
        self.assertEqual(len(c.componentes(rs[0])),1)
        self.assertEqual(c.estado(dict(rs[0],uuid='outra'))[0],'FORA')

    def test_separacao_respeitada_oposicao_e_referencia_alterada(self):
        rede=[tubo('a','LINESTRING(0 0,10 0)'),tubo('b','LINESTRING(20 0,30 0)')]
        sep=relacao('s',('a',1),('b',0),'SEPARADA')
        faltou=relacao('f',('a',1),('ausente',0))
        pend=relacao('p',('a',0),('b',1),'INDETERMINADA')
        rs=[sep,faltou,pend]
        c=ConferenciaConexoes(dict(construir(rede,conexoes=rs),participantes=rs))
        self.assertEqual(c.estado(sep)[0],'SEPARADA')
        self.assertEqual(c.estado(faltou)[0],'REFERENCIA_ALTERADA')
        self.assertEqual(c.estado(pend)[0],'PENDENTE')
        rs.append(relacao('uniu',('a',1),('b',0)))
        c=ConferenciaConexoes(dict(construir(rede,conexoes=rs),participantes=rs))
        self.assertEqual(c.estado(sep)[0],'INCOMPATIVEL')
        c=ConferenciaConexoes(dict(participantes=[],hipotese=dict(vinculos={'s':'rs'})))
        self.assertEqual(c.estado(sep)[0],'NAO_ENCONTRADA')


class Interface(unittest.TestCase):
    def setUp(self):
        fixture=etapa2.InterfaceGIS()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        self.t,self.c,self.aguardar=fixture.t,fixture.c,fixture.f.aguardar
        self.f=fixture.f
        self.addCleanup(lambda:setattr(self.t,'_edicao_limpa',self.t._assinatura_edicao()))

    def registros(self):
        t=self.t
        rs={}
        for i in range(360):
            u=f'r{i:03}'
            rs[u]=relacao(u,('a',0),('b',0),'CONFIRMADA' if i%3 else 'SEPARADA',
                         nome=f'Relação {i:03}',acompanhamento='VERIFICADO' if i%5 else 'PENDENTE')
            if i>=240:rs[u]['situacao']='HIPOTETICA'
        rs['desabilitada']=relacao('desabilitada',('a',0),('b',1),habilitado=False)
        t.registros.update(rs)
        t.preencher_conexoes(rs,set())
        return rs

    def operar(self,acao,escopo='FILTRO'):
        t=self.t
        t.acao_marcacao.setCurrentIndex(t.acao_marcacao.findData(acao))
        t.escopo_marcacao.setCurrentIndex(t.escopo_marcacao.findData(escopo))
        with patch.object(QMessageBox,'question',return_value=QMessageBox.Yes):
            return t.marcar_conexoes_lote()

    def test_lote_filtrado_apenas_uma_atualizacao_e_desfazer(self):
        rs=self.registros();t=self.t
        t.filtro_conexoes.setCurrentIndex(t.filtro_conexoes.findData('PROPOSTA'))
        with patch.object(t,'guardar_rascunho',return_value=True) as gravar, patch.object(
                t,'_participacao_alterada',wraps=t._participacao_alterada) as atualizar:
            self.assertTrue(self.operar('MARCAR'))
            self.assertEqual(len(t._selecionados()),120)
            self.assertIn('r240',t._selecionados())
            self.assertEqual((gravar.call_count,atualizar.call_count),(1,1))
            self.assertTrue(self.operar('CONFIRMADAS'))
            self.assertEqual(len(t._selecionados()),80)
            self.assertTrue(self.operar('VERIFICADAS'))
            self.assertEqual(len(t._selecionados()),96)
            self.assertEqual(rs['r243']['decisao'],'SEPARADA')
            self.assertEqual(rs['r245']['acompanhamento'],'PENDENTE')
            self.assertTrue(self.operar('DESMARCAR'))
            self.assertFalse(t._selecionados())
            self.assertTrue(t.desfazer_marcacao())
            self.assertEqual(len(t._selecionados()),96)

    def test_selecao_atravessa_paginas_e_respeita_ordenacao(self):
        self.registros();t=self.t
        t.conexoes_lista.sortItems(1,Qt.DescendingOrder)
        t.filtro_conexoes.setCurrentIndex(t.filtro_conexoes.findData('PROPOSTA'))
        with patch.object(t,'guardar_rascunho',return_value=True):
            self.assertTrue(self.operar('MARCAR','PAGINA'))
            self.assertEqual(len(t._selecionados()),100)
            t.selecionar_elegiveis(todas=True)
            self.assertEqual(len(t.conexoes_lista.selectionModel().selectedRows()),360)
            self.assertTrue(self.operar('INVERTER','SELECAO'))
            self.assertEqual(len(t._selecionados()),260)
        t.filtro_conexoes.setCurrentIndex(t.filtro_conexoes.findData('PROPOSTA'))
        self.assertEqual(t.localizar_conexao('r000')['uuid'],'r000')
        self.assertIsNone(t.filtro_conexoes.currentData())
        self.assertGreater(t._pagina_conexoes,0)
        self.assertEqual(t.conexoes_lista.currentItem().data(Qt.UserRole),'r000')

    def test_mapa_cria_conexao_e_execucao_identifica_revisao(self):
        t=self.t
        nova=camada('LineString',['LINESTRING(500 500,550 500)'],nome='Fonte sintética adicional')
        QgsProject.instance().addMapLayer(nova)
        self.f.cadastrar('PIPE',[nova])
        self.assertTrue(self.f.m.salvar())
        t.abrir()
        t.iniciar()
        self.aguardar()
        t.editar('CONEXAO',iniciar_mapa=True)
        self.aguardar()
        QTest.qWait(50)
        d=t._editor
        self.addCleanup(lambda:d.reject() if t._editor is d else None)
        self.assertTrue(d.isHidden(), (d.info.text(),t.status.text()))
        ts=list(d.tubos.values())
        self.assertGreaterEqual(len({p['camada'] for p in ts}),2)
        ts=[ts[0],next(p for p in ts if p['camada']!=ts[0]['camada'])]
        for p,f in zip(ts,(0.,.5)):
            xy=p['geom'].interpolate(f*p['geom'].length()).asPoint()
            self.c.mapa.canvas.setExtent(QgsRectangle(xy.x()-1,xy.y()-1,xy.x()+1,xy.y()+1))
            t._ferramenta[1].canvasClicked.emit(xy,Qt.LeftButton)
        self.assertEqual(len(d.portas),2)
        self.assertEqual(d.vinculos.count(),2)
        t._ferramenta[1].canvasClicked.emit(xy,Qt.RightButton)
        self.assertFalse(d.isHidden())
        self.assertIn('UID',d.vinculos.item(0).toolTip())
        d.nome.setText('Ligação ensaiada')
        d.decisao.setCurrentIndex(d.decisao.findData('CONFIRMADA'))
        d.acompanhamento.setCurrentIndex(d.acompanhamento.findData('VERIFICADO'))
        d.participar.setChecked(True)
        d.validar()
        self.assertIsNone(t._editor)
        u=t.conexoes_lista.currentItem().data(Qt.UserRole)
        self.assertIn(u,t._selecionados())
        self.assertIn('Nova execução',t.conexao_info.text())
        t._gravar_hipotese('Conexão confirmada')
        self.aguardar()
        self.assertIn('Hipótese salva',t.conexao_info.text())
        t.iniciar(modo='salva')
        self.aguardar()
        self.assertIn('Aplicada',t.conexao_info.text())
        self.assertEqual(t.dados['unioes_por_conexao'][u],1)
        self.assertEqual(len(pg.revisoes(t._base_complementos(),t.uid_projeto,u)),1)
