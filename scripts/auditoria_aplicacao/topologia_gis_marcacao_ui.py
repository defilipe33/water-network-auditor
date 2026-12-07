"""Marcação de relações em lote no rascunho da conectividade."""

from qgis.PyQt.QtCore import QItemSelection, QItemSelectionModel, Qt
from qgis.PyQt.QtWidgets import QComboBox, QHBoxLayout, QMessageBox

from .conferencia_conexoes_gis import planejar_marcacao
from .modelo_gis_ui import aviso, botao, expansivel


ESCOPOS = {'PAGINA': 'Página atual', 'FILTRO': 'Filtro completo (todas as páginas)',
           'SELECAO': 'Linhas selecionadas no filtro'}
ACOES = {'MARCAR': 'Marcar todas', 'DESMARCAR': 'Desmarcar todas',
         'CONFIRMADAS': 'Marcar somente confirmadas', 'VERIFICADAS': 'Marcar somente verificadas',
         'INVERTER': 'Inverter marcação'}


class MarcacaoConexoesGIS:
    def montar_marcacao_conexoes(self, layout):
        _, secao = expansivel(layout, 'Marcação em lote')
        secao.addWidget(aviso('O filtro acima define a categoria. Marcar aplica a interpretação existente, inclusive Sem conexão.'))
        self.escopo_marcacao = QComboBox()
        for escopo, texto in ESCOPOS.items():
            self.escopo_marcacao.addItem(texto, escopo)
        self.escopo_marcacao.setCurrentIndex(1)
        secao.addWidget(self.escopo_marcacao)
        self.acao_marcacao = QComboBox()
        for acao, texto in ACOES.items():
            self.acao_marcacao.addItem(texto, acao)
        secao.addWidget(self.acao_marcacao)
        linha = QHBoxLayout()
        secao.addLayout(linha)
        botao(linha, 'Aplicar marcação…', self.marcar_conexoes_lote)
        self.desfazer_marcacao_b = botao(linha, 'Desfazer lote', self.desfazer_marcacao)
        botao(secao, 'Selecionar elegíveis do filtro em todas as páginas', self.selecionar_elegiveis)
        botao(secao, 'Selecionar elegíveis de todas as categorias', lambda: self.selecionar_elegiveis(todas=True))
        self.lote_info = aviso()
        secao.addWidget(self.lote_info)
        self._lote_anterior = None
        self.desfazer_marcacao_b.setEnabled(False)

    def _contexto_lote(self):
        return self.uid_projeto, (self._hip_ativa or {}).get('rev')

    def _linhas_elegiveis(self, escopo):
        tabela = self.conexoes_lista
        selecionadas = ({i.row() for i in tabela.selectionModel().selectedRows()} if escopo == 'SELECAO' else None)
        for i in self._linhas_filtradas_conexoes():
            if escopo == 'PAGINA' and tabela.isRowHidden(i) or selecionadas is not None and i not in selecionadas:
                continue
            item = tabela.item(i)
            uid = item.data(Qt.UserRole)
            r = self._relacao_por_id(uid)
            if r and r['tipo'] == 'CONEXAO' and item.flags() & Qt.ItemIsUserCheckable:
                yield item, r

    def selecionar_elegiveis(self, _checked=False, *, todas=False):
        if self.central.ocupado():return
        if todas:self.filtro_conexoes.setCurrentIndex(0)
        tabela = self.conexoes_lista
        modelo = tabela.model()
        selecao = QItemSelection()
        n = 0
        for item, _ in self._linhas_elegiveis('FILTRO'):
            i = item.row()
            selecao.select(modelo.index(i, 0), modelo.index(i, tabela.columnCount()-1))
            n += 1
        tabela.selectionModel().select(selecao, QItemSelectionModel.ClearAndSelect)
        self.escopo_marcacao.setCurrentIndex(self.escopo_marcacao.findData('SELECAO'))
        self.lote_info.setText(f'{n} linhas elegíveis selecionadas em todas as páginas do filtro atual.')

    def marcar_conexoes_lote(self, _checked=False):
        if self.central.ocupado() or self._editor is not None:return False
        escopo = self.escopo_marcacao.currentData()
        acao = self.acao_marcacao.currentData()
        linhas = list(self._linhas_elegiveis(escopo))
        alteracoes = planejar_marcacao(((r, item.checkState()==Qt.Checked) for item,r in linhas), acao)
        marcar = sum(depois for _, depois in alteracoes.values())
        desmarcar = len(alteracoes)-marcar
        resumo = f'{ESCOPOS[escopo]} · {len(linhas)} elegíveis · marcar {marcar} · desmarcar {desmarcar}.'
        self.lote_info.setText(resumo)
        if not alteracoes:return False
        if len(alteracoes) >= 25 and QMessageBox.question(self, 'Conferir marcação em lote',
                resumo+'\nAplicar ao rascunho da hipótese?', QMessageBox.Yes | QMessageBox.Cancel,
                QMessageBox.Cancel) != QMessageBox.Yes:
            return False
        self._lote_anterior = self._contexto_lote(), {
            r['uuid']: (*alteracoes[r['uuid']], r['rev']) for _,r in linhas if r['uuid'] in alteracoes}
        self._alterar_marcas(linhas, {u: depois for u, (_,depois) in alteracoes.items()})
        self.desfazer_marcacao_b.setEnabled(True)
        self._preservar_marcacao(resumo)
        return True

    def _alterar_marcas(self, linhas, marcas):
        tabela = self.conexoes_lista
        bloqueada = tabela.blockSignals(True)
        ordenada = tabela.isSortingEnabled()
        tabela.setSortingEnabled(False)
        try:
            for item,r in linhas:
                if r['uuid'] in marcas:item.setCheckState(Qt.Checked if marcas[r['uuid']] else Qt.Unchecked)
        finally:
            tabela.setSortingEnabled(ordenada)
            tabela.blockSignals(bloqueada)
        self.filtrar_conexoes()
        self._participacao_alterada()

    def _preservar_marcacao(self, resumo):
        preservado = self._com_erro(self.guardar_rascunho)
        self._indicar_rascunho()
        self.lote_info.setText(resumo+(' Rascunho preservado.' if preservado else ' Alterações em edição. Confira o salvamento.'))

    def desfazer_marcacao(self, _checked=False):
        if not self._lote_anterior or self.central.ocupado() or self._editor is not None:return False
        contexto, alteracoes = self._lote_anterior
        self.limpar_desfazer_marcacao()
        if contexto != self._contexto_lote():return False
        linhas = []
        marcas = {}
        for i in range(self.conexoes_lista.count()):
            item = self.conexoes_lista.item(i)
            uid = item.data(Qt.UserRole)
            if uid in alteracoes and item.flags() & Qt.ItemIsUserCheckable:
                antes, depois, rev = alteracoes[uid]
                r = self._relacao_por_id(uid)
                if r and r['rev']==rev and (item.checkState()==Qt.Checked)==depois:
                    linhas.append((item,r))
                    marcas[uid] = antes
        if marcas:
            self._alterar_marcas(linhas, marcas)
            self._preservar_marcacao(f'{len(marcas)} marcações do lote restauradas.')
        return bool(marcas)

    def limpar_desfazer_marcacao(self):
        self._lote_anterior = None
        self.desfazer_marcacao_b.setEnabled(False)
