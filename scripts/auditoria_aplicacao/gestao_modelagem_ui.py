"""Edição cartográfica do uso de Pipes e dos vínculos de equipamentos."""

from collections import Counter, defaultdict
import json
import sqlite3

from qgis.PyQt import sip
from qgis.PyQt.QtCore import QItemSelection, QItemSelectionModel, Qt
from qgis.PyQt.QtWidgets import (QAbstractItemView,QCheckBox,QComboBox,QDialog,QDoubleSpinBox,QHBoxLayout,
    QInputDialog,QLineEdit,QMessageBox,QVBoxLayout)
from qgis.core import QgsGeometry,QgsPointXY

from . import gestao_modelagem as gm
from . import persistencia_grafo_gis as pg
from .investigacao_gis import geometria
from .captura_modelagem_ui import capturar
from .modelo_gis import identificar,revisoes
from .modelo_gis_ui import aviso,botao,formulario
from .tabelas_topologia_gis import TabelaGIS
from .validacao_modelbuilder_gis import linha


ROTULOS_USO={'A_DEFINIR':'A definir','DISTRIBUICAO':'Distribuição','ADUCAO':'Adução','RECALQUE':'Recalque',
             'OUTRA':'Outra','ATIVO':'Ativo','INATIVO':'Inativo','INCLUIDO':'Incluído','NAO_INCLUIDO':'Excluído',
             'MANTER':'Manter','INCLUIR':'Incluir','EXCLUIR':'Excluir'}
ROTULOS_EQUIPAMENTO={'PUMP':'Bomba','HYDRANT':'Hidrante','AIR_VALVE':'Ventosa','REGISTRO':'Válvula de isolamento',
                     'RESERVOIR':'Reservatório','TANK':'Tanque','BOOSTER':'Composição de booster',
                     'INVENTARIO':'Somente inventário'}


def _combo(valores):
    c=QComboBox()
    for u,texto in valores:c.addItem(texto,u)
    return c


class EdicaoModelagem(QDialog):
    def __init__(self,assistente,tipo,titulo):
        super().__init__(assistente)
        self.setWindowTitle(titulo)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.resize(925,600)
        self.assistente=assistente
        self.pagina=assistente.pagina
        self.tipo=tipo
        self.indice=None
        self.capturando=False
        self.projeto=assistente.projeto['uuid']
        m=assistente.previa['manifesto']
        self.contexto=gm.escopo(m)
        self.uid=gm.identidade(self.projeto,self.contexto,tipo)
        self.v=QVBoxLayout(self)
        self.status=aviso()
        self.atualizar_revisao()

    def atualizar_revisao(self):
        base=self.pagina._complementos()
        historico=pg.revisoes(base,self.projeto)
        self.revisao=gm.consultar(self.assistente.previa['manifesto'],historico)[self.tipo]
        self.local=next((r for r in reversed(historico) if r['uuid']==self.uid),{})
        self.itens=dict(self.revisao.get('itens',{}))

    def acao(self,fn):
        try:
            if (self.pagina.foto is not self.assistente.foto or self.pagina._projeto()['uuid']!=self.projeto):
                raise ValueError('A execução mudou. Reabra o gerenciador.')
            if self.pagina.central.ocupado():raise ValueError('Aguarde a atividade em curso.')
            return fn()
        except (ValueError,OSError,RuntimeError,sqlite3.Error) as erro:
            self.status.setText(str(erro))

    def salvar_registro(self,itens):
        d=dict(projeto_uid=self.projeto,escopo=self.contexto,itens=itens)
        pg.salvar_revisao(self.pagina._complementos(True),self.projeto,self.tipo,d,self.uid,self.local.get('rev'),
            referencia=(self.revisao['uuid'],self.revisao['rev']) if self.revisao and not self.local else None)
        self.atualizar_revisao()
        self.assistente.invalidar_validacao()

    def anterior(self):
        rs=pg.revisoes(self.pagina._complementos(),self.projeto,self.uid,tipo=self.tipo)
        return rs[-2]['itens'] if len(rs)>1 else {}

    def escolher_mapa(self,elementos,receber):
        capturar(self.pagina,self,elementos,self.pagina.crs_foto,lambda rs,g:receber(rs[0],g),
                 rotulo=self._rotulo_mapa,mensagem='Clique no elemento ou na posição. Esc cancela.',
                 iniciar=lambda:setattr(self,'capturando',True),
                 concluir=self._fim_captura,cancelar=self._fim_captura)

    def _fim_captura(self):
        self.capturando=False

    @staticmethod
    def _rotulo_mapa(p):
        return f"{gm.nome(p)} · {p.get('camada','')} · {p['uid'][:10]}"

    def closeEvent(self,evento):
        if self.capturando:self.pagina.cancelar_captura(reabrir=False)
        super().closeEvent(evento)


class UsoPipes(EdicaoModelagem):
    POR_PAGINA=100

    def __init__(self,assistente):
        super().__init__(assistente,gm.USO,'Gerenciar participação das tubulações')
        self.pipes=assistente.previa['pipes']
        self.todos={p['uid']:p for p in self.pipes}
        self.adicionados=set()
        self.linhas=[]
        self.selecao=set()
        self.pagina_lista=0
        self.total_lista=0
        v=self.v
        v.addWidget(aviso('Conectividade pertence à hipótese. Exportação e atividade pertencem ao perfil ModelBuilder. '
                         'As opções Sem alterar preservam as decisões anteriores.'))
        self.pesquisa=QLineEdit()
        self.pesquisa.setPlaceholderText('Filtrar pelo ID GIS, Label, identidade ou camada')
        self.pesquisa.textChanged.connect(self.atualizar)
        v.addWidget(self.pesquisa)
        self.segmento=QCheckBox('Registrar exceções de função, exportação e atividade por segmento')
        v.addWidget(self.segmento)
        self.segmento.toggled.connect(self.atualizar)
        faixa=QHBoxLayout()
        v.addLayout(faixa)
        botao(faixa,'Selecionar tubulações no mapa',lambda:self.acao(self.mapa)).setObjectName('Principal')
        botao(faixa,'Selecionar por retângulo',lambda:self.acao(lambda:self.mapa(retangulo=True)))
        botao(faixa,'Adicionar seleção QGIS',lambda:self.acao(self.selecao_qgis))
        botao(faixa,'Adicionar pelo filtro',lambda:self.acao(self.filtrar))
        botao(faixa,'Adicionar por atributo…',lambda:self.acao(self.filtrar_atributo))
        botao(faixa,'Adicionar conjunto…',lambda:self.acao(self.adicionar_conjunto))
        self.tabela=TabelaGIS()
        self.tabela.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.tabela.colunas(('ID GIS','Label','Camada','Na análise','Participação pretendida',
                             'Exportar','Atividade pretendida','Função','Justificativa','UID','Data / revisão'))
        self.tabela.setSortingEnabled(True)
        self.tabela.horizontalHeader().setSortIndicator(0,Qt.AscendingOrder)
        self.tabela.cellDoubleClicked.connect(lambda i,_:self.acao(lambda:self.destacar([self._uid_linha(i)])))
        self.tabela.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tabela.customContextMenuRequested.connect(self.menu)
        self.tabela.itemSelectionChanged.connect(self._guardar_selecao)
        v.addWidget(self.tabela,1)
        navegacao=QHBoxLayout()
        v.addLayout(navegacao)
        self.pagina_ant=botao(navegacao,'‹ Anterior',lambda:self.paginar(-1))
        self.pagina_status=aviso()
        navegacao.addWidget(self.pagina_status,1)
        self.pagina_seg=botao(navegacao,'Próxima ›',lambda:self.paginar(1))
        faixa=QHBoxLayout()
        v.addLayout(faixa)
        botao(faixa,'Inverter linhas selecionadas',self.inverter_selecao)
        botao(faixa,'Limpar seleção',lambda:self._selecionar_chaves(set()))
        botao(faixa,'Retirar linhas da lista',lambda:self.acao(self.retirar))
        botao(faixa,'Destacar classificações',lambda:self.acao(self.destacar_classificacoes))
        f=formulario(v)
        self.funcao=self._opcoes(gm.FUNCOES)
        self.atividade=self._opcoes(gm.ATIVIDADES)
        self.participacao=self._opcoes(gm.PARTICIPACAO)
        self.exportacao=self._opcoes(gm.EXPORTACAO)
        self.perfil_atual=aviso()
        f.addRow('Perfil do pacote',self.perfil_atual)
        self.nota=QLineEdit()
        self.segmento.toggled.connect(self._trocar_modo)
        f.addRow('Função da seleção',self.funcao)
        f.addRow('Atividade pretendida',self.atividade)
        f.addRow('Participação pretendida',self.participacao)
        f.addRow('Exportação no perfil',self.exportacao)
        f.addRow('Justificativa',self.nota)
        faixa=QHBoxLayout()
        v.addLayout(faixa)
        botao(faixa,'Gravar decisões da seleção',lambda:self.acao(self.gravar))
        botao(faixa,'Criar conjuntos',lambda:self.acao(self.criar_conjuntos))
        botao(faixa,'Aplicar participação em hipótese derivada',lambda:self.acao(self.derivar))
        v.addWidget(self.status)
        self.atualizar()

    @staticmethod
    def _opcoes(valores):
        return _combo(((None,'Sem alterar'),*((k,ROTULOS_USO[k]) for k in valores)))

    def _trocar_modo(self,ativo):
        if ativo:self.participacao.setCurrentIndex(0)
        self.participacao.setEnabled(not ativo)

    def _chave(self,p):
        return p['uid'] if self.segmento.isChecked() else p['original']

    def _correspondencias(self):
        termo=self.pesquisa.text().strip().casefold()
        return {self._chave(p):p for p in self.pipes if not termo or any(termo in str(p.get(k) or '').casefold()
                 for k in ('gis_id','label','uid','original','camada','funcao'))}

    def atualizar(self,*_):
        if not hasattr(self,'tabela'):return
        ps=self._correspondencias()
        perfil=self.assistente.decisoes_pacote
        chaves=(self.adicionados|self.itens.keys()|perfil.keys())&ps.keys()
        atual=self.assistente.perfis.get(self.assistente.perfis_combo.currentData(),{})
        self.perfil_atual.setText((atual['nome']+' · '+atual['rev'][:8]) if atual else
                                 'Novo perfil · gravado ao alterar exportação ou atividade')
        todos=sorted(chaves,key=lambda u:(gm.nome(ps[u]),u))
        ultima=max(0,(len(todos)-1)//self.POR_PAGINA)
        self.pagina_lista=min(max(0,self.pagina_lista),ultima)
        inicio=self.pagina_lista*self.POR_PAGINA
        self.linhas=todos[inicio:inicio+self.POR_PAGINA]
        apresentados=defaultdict(list)
        for p in self._com_decisoes()['pipes']:apresentados[self._chave(p)].append(p)
        bloqueada=self.tabela.blockSignals(True)
        self.tabela.setSortingEnabled(False)
        self.tabela.limpar()
        for u in self.linhas:
            p=ps[u]
            d=self.itens.get(u,{})
            valores=apresentados[u]
            def situacao_unica(campo,padrao=None):
                opcoes={v.get(campo,padrao) for v in valores}
                return next(iter(opcoes)) if len(opcoes)==1 else 'Misto'
            e=perfil.get(u,{})
            estados=[situacao_unica('participacao'),d.get('participacao'),situacao_unica('exportacao','INCLUIR'),
                     situacao_unica('atividade'),situacao_unica('funcao')]
            item=self.tabela.inserir((p.get('gis_id'),p.get('label'),p.get('camada'),
                *(ROTULOS_USO.get(v,v) for v in estados),e.get('nota') or d.get('nota'),u,
                ('Hipótese '+self.revisao.get('rev','')[:8] if d else '')+
                (' · Perfil '+atual.get('rev','')[:8] if e else '')),u)
            if u in self.selecao:self.tabela.selectionModel().select(
                self.tabela.model().index(item.row(),0),QItemSelectionModel.Select|QItemSelectionModel.Rows)
        self.tabela.setSortingEnabled(True)
        self.linhas=[self._uid_linha(i) for i in range(self.tabela.rowCount())]
        self.tabela.blockSignals(bloqueada)
        self.pagina_ant.setEnabled(self.pagina_lista>0)
        self.pagina_seg.setEnabled(self.pagina_lista<ultima)
        self.total_lista=len(chaves)
        self._indicar_selecao()
        ausentes=len((self.itens.keys()|perfil.keys())-{p[k] for p in self.pipes for k in ('uid','original')})
        self.status.setText(f'{len(chaves)} correspondências · {len(self.itens)} decisões da hipótese '
                            f'· {len(perfil)} decisões do perfil'
                            + (f' · {ausentes} referências fora do inventário atual' if ausentes else ''))

    def paginar(self,delta):
        self.pagina_lista+=delta
        self.atualizar()

    def _indicar_selecao(self):
        total=max(1,(self.total_lista+self.POR_PAGINA-1)//self.POR_PAGINA)
        self.pagina_status.setText(f'Página {self.pagina_lista+1}/{total} · {len(self.selecao)} selecionados')

    def _guardar_selecao(self):
        exibidas={self._uid_linha(i) for i in range(self.tabela.rowCount())}
        self.selecao.difference_update(exibidas)
        self.selecao.update(i.data(Qt.UserRole) for i in self.tabela.selectionModel().selectedRows())
        self._indicar_selecao()

    def _uid_linha(self,i):
        item=self.tabela.item(i,0)
        return item.data(Qt.UserRole) if item else None

    def _com_decisoes(self):
        return gm.aplicar_perfil(gm.classificar(self.assistente.previa,self.revisao),self.assistente.decisoes_pacote)

    def _selecionados(self):
        ids=self.selecao & self._correspondencias().keys()
        if not ids:raise ValueError('Selecione um ou mais registros na tabela.')
        return ids

    def adicionar(self,chaves):
        self.adicionados.update(chaves)
        self.atualizar()

    def mapa(self,retangulo=False):
        antigos=set(self.selecao)&self._correspondencias().keys()
        escolhidos=set(antigos)
        def iniciar():
            self.capturando=True
            if escolhidos:self.destacar(escolhidos,aproximar=False)
        def escolher(rs,_):
            chaves={self._chave(p) for p in rs}
            if retangulo:escolhidos.update(chaves)
            else:escolhidos.symmetric_difference_update(chaves)
            self.destacar(escolhidos,aproximar=False)
            dica=f' · {self._rotulo_mapa(rs[0])}' if not retangulo else ''
            self.pagina._mensagem_captura(f'{len(escolhidos)} Pipes selecionados{dica}. '
                'Botão direito conclui a seleção. Esc cancela.')
        def concluir():
            self._fim_captura()
            self.pesquisa.clear()
            self.adicionados.difference_update(antigos-escolhidos)
            self.adicionados.update(escolhidos)
            ps=self._correspondencias()
            todas=sorted((self.adicionados|self.itens.keys()|self.assistente.decisoes_pacote.keys())&ps.keys(),
                         key=lambda u:(gm.nome(ps[u]),u))
            primeira=next((i for i,u in enumerate(todas) if u in escolhidos),0)
            self.pagina_lista=primeira//self.POR_PAGINA
            self._selecionar_chaves(escolhidos)
            self.atualizar()
            self.status.setText(f'{len(escolhidos)} Pipes selecionados no mapa. Escolha as decisões a gravar.')
        def cancelar():
            self._fim_captura()
            self.destacar(antigos,aproximar=False)
        modelo='Clique nos dois cantos opostos do retângulo.' if retangulo else 'Clique para adicionar ou retirar Pipes.'
        nivel='segmentos derivados' if self.segmento.isChecked() else 'Pipes físicos completos'
        capturar(self.pagina,self,self.pipes,self.pagina.crs_foto,escolher,rotulo=self._rotulo_mapa,
                 mensagem=f'{nivel.capitalize()}. {modelo} Botão direito conclui. Esc cancela.',
                 muitos=True,retangulo=retangulo,iniciar=iniciar,concluir=concluir,cancelar=cancelar)

    def _selecionar_chaves(self,chaves):
        self.selecao=set(chaves)
        bloqueada=self.tabela.blockSignals(True)
        modelo=self.tabela.model()
        selecao=QItemSelection()
        for i in range(self.tabela.rowCount()):
            if self._uid_linha(i) in chaves:
                selecao.select(modelo.index(i,0),modelo.index(i,self.tabela.columnCount()-1))
        self.tabela.selectionModel().select(selecao,QItemSelectionModel.ClearAndSelect)
        self.tabela.blockSignals(bloqueada)
        self._indicar_selecao()

    def selecao_qgis(self):
        fontes=next((r['fontes'] for r in revisoes(self.assistente.projeto)
                     if r['uuid']==self.assistente.previa['manifesto'].get('modelo_cadastral_rev')),())
        camadas=self.pagina.central.modelo_gis.camadas()
        ids={f['uid']:set(c.selectedFeatureIds()) for f in fontes if f['categoria']=='PIPE'
             and (c:=identificar(f,camadas))}
        chaves={self._chave(p) for p in self.pipes if any(p.get('fid_origem') in ids.get(u,()) for u in p['fontes'])}
        if not chaves:raise ValueError('A seleção QGIS não contém Pipes que correspondam a esta prévia.')
        self.adicionar(chaves)

    def filtrar(self):
        if not self.pesquisa.text().strip():raise ValueError('Digite um filtro antes de adicionar suas correspondências.')
        self.adicionar(self._correspondencias())

    def filtrar_atributo(self):
        atributos={r['uid']:r.get('atributos_originais') or {} for r in self.assistente.previa['cadastro']
                   if r['categoria']=='PIPE'}
        campos=sorted({c for valores in atributos.values() for c in valores})
        if not campos:raise ValueError('O inventário não contém atributos de Pipe.')
        campo,ok=QInputDialog.getItem(self,'Filtrar Pipes','Atributo',campos,editable=False)
        if not ok:return
        valor,ok=QInputDialog.getText(self,'Filtrar Pipes','Valor exato no atributo '+campo)
        if ok:
            self.adicionar(self._chave(p) for p in self.pipes
                           if str(atributos.get(p['parte'],{}).get(campo,''))==valor)

    def adicionar_conjunto(self):
        from .seletor_multiplos import escolher
        conjuntos=self.assistente.conjuntos
        if not conjuntos:raise ValueError('Não há conjuntos disponíveis nesta execução.')
        ids=escolher(self,'Selecionar conjuntos de Pipes',
                     [(u,r['nome'],r['categoria']) for u,r in conjuntos.items()])
        if not ids:return
        uids={m['uid'] for u in ids for m in conjuntos[u]['membros'] if m['tipo']=='PIPE'}
        self.adicionar(self._chave(p) for p in self.pipes if p['uid'] in uids)

    def inverter_selecao(self):
        modelo=self.tabela.selectionModel()
        marcadas={i.row() for i in modelo.selectedRows()}
        nova=QItemSelection()
        for i in range(self.tabela.rowCount()):
            if i not in marcadas:nova.select(self.tabela.model().index(i,0),
                                            self.tabela.model().index(i,self.tabela.columnCount()-1))
        modelo.select(nova,QItemSelectionModel.ClearAndSelect)

    def retirar(self):
        chaves=self._selecionados()
        self.adicionados.difference_update(chaves)
        self.selecao.difference_update(chaves)
        self.atualizar()

    def _salvar_perfil(self,itens):
        a=self.assistente
        anterior=a.decisoes_pacote
        a.decisoes_pacote=itens
        try:a._salvar_perfil()
        except (ValueError,OSError,RuntimeError,sqlite3.Error):
            a.decisoes_pacote=anterior
            raise
        a.invalidar_validacao()

    def gravar(self):
        fonte=self._correspondencias()
        itens=dict(self.itens)
        perfil=dict(self.assistente.decisoes_pacote)
        funcao,participacao=self.funcao.currentData(),self.participacao.currentData()
        exportacao,atividade=self.exportacao.currentData(),self.atividade.currentData()
        nota=self.nota.text().strip()
        selecionados=self._selecionados()
        if len(selecionados)>1 and QMessageBox.question(self,'Gravar decisões dos Pipes',
                f'Aplicar as opções escolhidas a {len(selecionados)} registros?',
                QMessageBox.Yes|QMessageBox.Cancel,QMessageBox.Cancel)!=QMessageBox.Yes:return
        for u in selecionados:
            p=fonte[u]
            ref=dict(original=p['original'])
            if self.segmento.isChecked():ref.update(parte=p['parte'],intervalo=[p['inicio'],p['fim']])
            if funcao or participacao:
                d=itens.get(u,{})
                itens[u]=dict(ref,funcao=funcao or d.get('funcao') or p.get('funcao') or 'A_DEFINIR',
                    atividade=d.get('atividade','A_DEFINIR'),atividade_por_perfil=d.get('atividade_por_perfil',not d),
                    participacao=participacao or d.get('participacao','MANTER'),nota=nota or d.get('nota',''))
            if exportacao or atividade:
                d=perfil.get(u,{})
                perfil[u]=dict(ref,exportacao=exportacao or d.get('exportacao'),atividade=atividade or d.get('atividade'),
                               nota=nota or d.get('nota',''))
        if itens==self.itens and perfil==self.assistente.decisoes_pacote:
            raise ValueError('Escolha quais decisões da seleção devem mudar.')
        if perfil!=self.assistente.decisoes_pacote:self._salvar_perfil(perfil)
        if itens!=self.itens:self.salvar_registro(itens)
        self.atualizar()

    def desfazer(self,reverter=False):
        ant=self.anterior() if reverter else {}
        a=self.assistente
        uid_perfil=a.perfis_combo.currentData()
        rs=pg.revisoes(self.pagina._complementos(),self.projeto,uid_perfil,
                       tipo='MODELBUILDER_PERFIL') if reverter and uid_perfil else ()
        anteriores=rs[-2].get('decisoes_pipes',{}) if len(rs)>1 else {}
        itens=dict(self.itens)
        perfil=dict(a.decisoes_pacote)
        for u in self._selecionados():
            if u in ant:itens[u]=ant[u]
            else:itens.pop(u,None)
            if u in anteriores:perfil[u]=anteriores[u]
            else:perfil.pop(u,None)
        if perfil!=a.decisoes_pacote:self._salvar_perfil(perfil)
        if itens!=self.itens:self.salvar_registro(itens)
        self.atualizar()

    def reverter_campo(self,campo):
        no_perfil=campo in ('atividade','exportacao')
        a=self.assistente
        if no_perfil:
            uid=a.perfis_combo.currentData()
            if not uid:raise ValueError('Escolha um perfil salvo para consultar suas decisões.')
            tipo,chave='MODELBUILDER_PERFIL','decisoes_pipes'
            atuais=a.decisoes_pacote
        else:
            uid,tipo,chave=self.uid,gm.USO,'itens'
            atuais=self.itens
        historico=pg.revisoes(self.pagina._complementos(),self.projeto,uid,tipo=tipo)
        itens=dict(atuais)
        fontes=self._correspondencias()
        for u in self._selecionados():
            if u not in itens:continue
            d=dict(itens[u])
            valor=d.get(campo)
            padrao=('MANTER' if campo=='participacao' else (fontes[u].get('funcao') or 'A_DEFINIR')
                    if campo=='funcao' else None)
            anterior=next((v for r in reversed(historico[:-1])
                           if (v:=r.get(chave,{}).get(u,{}).get(campo,padrao))!=valor),padrao)
            if no_perfil and anterior is None:d.pop(campo,None)
            else:d[campo]=anterior
            if no_perfil and not (d.get('atividade') or d.get('exportacao')):itens.pop(u)
            else:itens[u]=d
        if itens==atuais:raise ValueError('A seleção já está na configuração anterior deste campo.')
        if no_perfil:self._salvar_perfil(itens)
        else:self.salvar_registro(itens)
        self.atualizar()

    def menu(self,ponto):
        from qgis.PyQt.QtWidgets import QMenu
        menu=QMenu(self)
        for texto,fn in (('Aproximar seleção',lambda:self.destacar(self._selecionados())),
                         ('Reverter decisão anterior',lambda:self.desfazer(True)),
                         ('Remover decisão atual',self.desfazer)):
            menu.addAction(texto,lambda _,f=fn:self.acao(f))
        revert=menu.addMenu('Reverter uma decisão da seleção')
        for campo,nome in (('atividade','Atividade pretendida'),('exportacao','Exportação no perfil'),
                           ('participacao','Participação na análise'),('funcao','Função')):
            revert.addAction(nome,lambda _,k=campo:self.acao(lambda:self.reverter_campo(k)))
        menu.exec_(self.tabela.viewport().mapToGlobal(ponto))

    def destacar(self,chaves,aproximar=True):
        alvos=set(chaves)
        geometrias=[g for p in self.pipes if self._chave(p) in alvos and (g:=linha(p))]
        self.pagina.central.mapa.destacar_investigacao(
            [('tubo',QgsGeometry.collectGeometry(geometrias))] if geometrias else [],self.pagina.crs_foto,aproximar)

    def destacar_classificacoes(self):
        d=gm.classificar(self.assistente.previa,self.revisao)
        self.pagina.central.mapa.destacar_investigacao(
            [('uso_'+p['funcao'],linha(p)) for p in d['pipes'] if p.get('uso_pipe_rev')],self.pagina.crs_foto,True)
        self.status.setText('Azul · distribuição. Verde · adução. Laranja · recalque. Roxo · outra. Cinza · a definir.')

    def criar_conjuntos(self):
        previa=self._com_decisoes()
        base=self.pagina._complementos(True)
        atuais=pg.vigentes(base,self.projeto)
        n=0
        for d in gm.selecoes_de_uso(previa):
            uid=d['uuid']
            pg.salvar_revisao(base,self.projeto,'CONJUNTO_WG',d,uid,atuais.get(uid,{}).get('rev'))
            n+=1
        self.assistente.recarregar_conjuntos()
        self.status.setText(f'{n} conjuntos de função e atividade gravados.')

    def derivar(self):
        h=self.assistente.foto.get('hipotese')
        d=gm.hipoteses_de_uso(h,self.assistente.previa,self.itens)
        n=len(d['configuracao']['parametros'].get('pipes_excluidos',()))
        associacoes=gm.consultar(self.assistente.previa['manifesto'],
            pg.revisoes(self.pagina._complementos(),self.projeto))[gm.EQUIPAMENTOS]
        p=gm.aplicar_associacoes(self.assistente.previa,associacoes)
        efeitos=gm.impacto_participacao(self.assistente.foto,p,h['configuracao']['parametros'].get('pipes_excluidos',()),
                                       d['configuracao']['parametros'].get('pipes_excluidos',()))
        if QMessageBox.question(self,'Criar hipótese derivada',
            f'{efeitos}\n\nA nova hipótese terá {n} Pipes físicos explicitamente excluídos. Continuar?',
            QMessageBox.Yes|QMessageBox.No,QMessageBox.No)!=QMessageBox.Yes:return
        r=pg.salvar_revisao(self.pagina._complementos(True),self.projeto,'HIPOTESE',d,
                            referencia=(h['uuid'],h['rev']))
        self.assistente.executar_derivada(r,None)


class AssociarEquipamentos(EdicaoModelagem):
    ESTADOS={'PRONTO_MODELBULDER':'Pronto para ModelBuilder','ASSOCIADO_PENDENTE':'Associado, revisar pendências',
             'SEM_VINCULO':'Sem vínculo topológico','SOMENTE_INVENTARIO':'Somente inventário'}

    def __init__(self,assistente,uid=None):
        super().__init__(assistente,gm.EQUIPAMENTOS,'Associar equipamento à rede')
        self.equipamentos={r['uid']:r for r in assistente.previa['equipamentos']}
        self.pipes={p['uid']:p for p in assistente.previa['pipes']}
        self.uid_eq=uid if uid in self.equipamentos else None
        self.uid_pipe=None
        self.plano=None
        self.composicao=None
        self.linhas=[]
        v=self.v
        self.cobertura=aviso()
        v.addWidget(self.cobertura)
        self.filtro=QLineEdit()
        self.filtro.setPlaceholderText('Filtrar equipamentos por tipo, Label, ID GIS ou UID')
        self.filtro.textChanged.connect(self.atualizar_tabela)
        v.addWidget(self.filtro)
        self.tabela=TabelaGIS()
        self.tabela.colunas(('Categoria GIS','Equipamento','ID GIS','UID','Associação','ModelBuilder','Motivo'))
        self.tabela.itemSelectionChanged.connect(self._selecionar)
        self.tabela.cellDoubleClicked.connect(lambda *_:self.acao(self.destacar))
        v.addWidget(self.tabela,1)
        acoes=QHBoxLayout()
        v.addLayout(acoes)
        botao(acoes,'Equipamento no mapa',lambda:self.acao(self.equipamento_mapa))
        botao(acoes,'Selecionar tubulação no mapa',lambda:self.acao(self.pipe_mapa))
        botao(acoes,'Pesquisar Pipe…',lambda:self.acao(self.pipe_lista))
        botao(acoes,'Ajustar posição no mapa',lambda:self.acao(lambda:self.pipe_mapa(True)))
        f=formulario(v)
        self.alvo=aviso('Selecione o equipamento e o Pipe.')
        f.addRow('Referências',self.alvo)
        self.hidraulico=_combo((t,ROTULOS_EQUIPAMENTO.get(t,t)) for t in gm.TIPOS_EQ)
        self.fracao=QDoubleSpinBox()
        self.fracao.setRange(0.,1.)
        self.fracao.setDecimals(9)
        self.fracao.setSingleStep(.01)
        self.montante=_combo(((None,'Escolher entrada'),))
        self.jusante=_combo(((None,'Escolher saída'),))
        self.nota=QLineEdit()
        self.incluir_modelbuilder=QCheckBox('Incluir o tipo no perfil atual do pacote')
        f.addRow('Tipo hidráulico',self.hidraulico)
        f.addRow('Posição no segmento · 0 a 1',self.fracao)
        f.addRow('Montante / sucção',self.montante)
        f.addRow('Jusante / recalque',self.jusante)
        f.addRow('Justificativa',self.nota)
        f.addRow(self.incluir_modelbuilder)
        self.hidraulico.currentIndexChanged.connect(self._invalidar)
        self.hidraulico.currentIndexChanged.connect(self._tipo_mudou)
        self.fracao.valueChanged.connect(self._alterar_posicao)
        self.montante.currentIndexChanged.connect(self._invalidar)
        self.jusante.currentIndexChanged.connect(self._invalidar)
        self.nota.textChanged.connect(self._invalidar)
        faixa=QHBoxLayout()
        v.addLayout(faixa)
        botao(faixa,'Composição do booster…',lambda:self.acao(self.editar_composicao))
        botao(faixa,'Pré-visualizar',lambda:self.acao(self.prever))
        self.gravar_b=botao(faixa,'Confirmar associação',lambda:self.acao(self.gravar))
        self.gravar_b.setEnabled(False)
        botao(faixa,'Remover associação',lambda:self.acao(self.remover))
        botao(faixa,'Reverter',lambda:self.acao(lambda:self.remover(True)))
        botao(faixa,'Revalidar',lambda:self.acao(self.assistente.validar))
        v.addWidget(self.status)
        self.atualizar_tabela()
        if self.uid_eq:self.editar(self.uid_eq)

    def atualizar_tabela(self):
        if not hasattr(self,'tabela'):return
        dados=(self.assistente._validado or ('',{}))[1]
        estado={r['uid']:r for r in dados.get('inventario_equipamentos',())}
        c=Counter(r['situacao'] for r in estado.values())
        self.cobertura.setText(f"{len(self.equipamentos)} cadastrados · {len(self.itens)} decisões registradas · "
            +(' · '.join(f'{self.ESTADOS[k]} {q}' for k,q in sorted(c.items())) if c else 'Use Revalidar para conferir a cobertura.'))
        termo=self.filtro.text().casefold().strip()
        itens=[u for u,r in self.equipamentos.items() if not termo or any(
            termo in str(r.get(k) or '').casefold() for k in ('uid','categoria','id','label'))]
        self.linhas=sorted(itens,key=lambda u:(self.equipamentos[u]['categoria'],gm.nome(self.equipamentos[u]),u))[:500]
        self.tabela.blockSignals(True)
        try:
            self.tabela.limpar()
            for u in self.linhas:
                e=self.equipamentos[u]
                r=estado.get(u,{})
                self.tabela.inserir((e['categoria'],gm.nome(e),e.get('id'),u,
                    'Manual' if u in self.itens else 'Cadastral' if e.get('declaracoes') else 'Pendente',
                    self.ESTADOS.get(r.get('situacao'),'A validar'),'; '.join(r.get('motivos',()))))
            if self.uid_eq in self.linhas:self.tabela.selectRow(self.linhas.index(self.uid_eq))
        finally:self.tabela.blockSignals(False)
        self.status.setText(f'{len(self.linhas)} de {len(itens)} equipamentos no filtro.')

    def _selecionar(self):
        if 0<=self.tabela.currentRow()<len(self.linhas):
            self.editar(self.linhas[self.tabela.currentRow()])

    def editar(self,u):
        self.uid_eq=u
        self.uid_pipe=None
        self.composicao=None
        e=self.equipamentos[u]
        d=self.itens.get(u,{})
        tipo=d.get('hidraulico',e['categoria'])
        self.hidraulico.setCurrentIndex(self.hidraulico.findData(tipo if tipo in gm.TIPOS_EQ else 'INVENTARIO'))
        self._tipo_mudou()
        self.nota.setText(d.get('nota',''))
        self.composicao=d.get('composicao')
        if (alvo:=self.pipes.get(d.get('segmento'))) is None and d:
            candidatos=[p for p in self.pipes.values() if p['parte']==d['parte'] and p['inicio']<=d['fracao']<=p['fim']]
            alvo=candidatos[0] if len(candidatos)==1 else None
        if alvo:
            self.uid_pipe=alvo['uid']
            f=(d['fracao']-alvo['inicio'])/(alvo['fim']-alvo['inicio'])
            self.fracao.setValue(f)
            self._opcoes_orientacao()
            for c,k in ((self.montante,'montante'),(self.jusante,'jusante')):
                c.setCurrentIndex(max(0,c.findData(d.get(k))))
        else:
            self._opcoes_orientacao()
        self._invalidar()

    def equipamento_mapa(self):
        def escolher_eq(e,_):
            self.editar(e['uid'])
            self.atualizar_tabela()
        self.escolher_mapa(self.equipamentos.values(),escolher_eq)

    def pipe_mapa(self,ajustar=False):
        if self.uid_eq is None:raise ValueError('Escolha primeiro o equipamento.')
        if ajustar and self.uid_pipe is None:raise ValueError('Escolha o Pipe antes de ajustar a posição.')
        ps=[self.pipes[self.uid_pipe]] if ajustar else list(self.pipes.values())
        self.escolher_mapa(ps,lambda p,g:self.adotar_pipe(p['uid'],g if ajustar else None))

    def pipe_lista(self):
        termo,ok=QInputDialog.getText(self,'Pesquisar Pipe','ID GIS, Label ou prefixo do UID')
        if not ok or not termo.strip():return
        busca=termo.casefold().strip()
        ps={f"{gm.nome(p)} · {p.get('camada','')} · {u[:12]}":u for u,p in self.pipes.items()
            if any(busca in str(p.get(k) or '').casefold() for k in ('uid','gis_id','label'))}
        if not ps:raise ValueError('Nenhum Pipe selecionável corresponde à pesquisa.')
        nome,ok=QInputDialog.getItem(self,'Selecionar Pipe','Tubulação ou segmento',list(ps),0,False)
        if ok:self.adotar_pipe(ps[nome])

    def adotar_pipe(self,u,clique=None):
        if self.uid_eq is None:raise ValueError('Escolha primeiro o equipamento.')
        p=self.pipes[u]
        e=self.equipamentos[self.uid_eq]
        g=linha(p)
        f=g.lineLocatePoint(clique)/g.length() if clique else None
        pos=gm.posicionar(self.assistente.previa,e,p,posicao=f)
        self.uid_pipe=u
        self.fracao.setValue((pos['fracao']-p['inicio'])/(p['fim']-p['inicio']))
        self._opcoes_orientacao()
        self._invalidar()
        self.destacar()

    def _alterar_posicao(self,*_):
        self._opcoes_orientacao()
        self._invalidar()

    def _tipo_mudou(self,*_):
        b=self.assistente.tipos.get(self.hidraulico.currentData())
        self.incluir_modelbuilder.setEnabled(b is not None)
        self.incluir_modelbuilder.setChecked(bool(b is not None and b.isChecked()))

    def _opcoes_orientacao(self):
        p=self.pipes.get(self.uid_pipe)
        valores=[]
        if p:
            f=self.fracao.value()
            if 0.<f<1.:
                valores=[('PORTA_A','Lado da ponta A do segmento'),('PORTA_B','Lado da ponta B do segmento')]
            else:
                no=p['no_a'] if f==0. else p['no_b']
                valores=[(q['uid'],f"{gm.nome(q)} · {q['uid'][:8]}") for q in self.pipes.values()
                         if no in (q['no_a'],q['no_b'])]
        for combo,rotulo in ((self.montante,'Escolher entrada'),(self.jusante,'Escolher saída')):
            antiga=combo.currentData()
            combo.blockSignals(True)
            combo.clear()
            combo.addItem(rotulo,None)
            for u,nome in valores:combo.addItem(nome,u)
            combo.setCurrentIndex(max(0,combo.findData(antiga)))
            combo.blockSignals(False)

    def _invalidar(self,*_):
        self.plano=None
        if hasattr(self,'gravar_b'):self.gravar_b.setEnabled(False)
        e,p=self.equipamentos.get(self.uid_eq),self.pipes.get(self.uid_pipe)
        self.alvo.setText(f"{gm.nome(e) if e else 'Equipamento a escolher'} → {gm.nome(p) if p else 'Pipe a escolher'}")

    def editar_composicao(self):
        if self.hidraulico.currentData()!='BOOSTER':raise ValueError('Selecione Composição de booster como tipo hidráulico.')
        texto,ok=QInputDialog.getMultiLineText(self,'Composição do booster',
            'Identifique os componentes pelos WNA_UIDs exportáveis. Deixe os campos incompletos como pendência.',
            json.dumps(self.composicao or dict(bombas=[],pipes=[],succao=None,recalque=None,nos=[],dispositivos=[]),
                       ensure_ascii=False,indent=2))
        if ok:
            d=json.loads(texto)
            if not isinstance(d,dict):raise ValueError('A composição precisa ser um objeto JSON.')
            self.composicao=d
            self._invalidar()

    def _posicao(self):
        if self.uid_eq is None or self.uid_pipe is None:raise ValueError('Escolha um equipamento e um Pipe.')
        return gm.posicionar(self.assistente.previa,self.equipamentos[self.uid_eq],self.pipes[self.uid_pipe],
                            posicao=self.fracao.value())

    def destacar(self):
        e=self.equipamentos.get(self.uid_eq)
        if e is None:return
        itens=[('equipamento',geometria(e.get('wkb')))]
        if self.uid_pipe:
            p=self.pipes[self.uid_pipe]
            d=self._posicao()
            pts=[QgsPointXY(*d[k]) for k in ('xy_original','xy_adotada')]
            itens.extend([('tubo',linha(p)),('local',QgsGeometry.fromPointXY(pts[1])),
                          ('vinculo',QgsGeometry.fromPolylineXY(pts))])
        self.pagina.central.mapa.destacar_investigacao(itens,self.pagina.crs_foto,True)

    def prever(self):
        a=self._posicao()
        t=self.hidraulico.currentData()
        mont,jus=self.montante.currentData(),self.jusante.currentData()
        if t in gm.DIRECIONAIS and mont and jus and mont==jus:
            raise ValueError('Escolha lados de entrada e saída distintos.')
        self.plano=dict(a,hidraulico=t,montante=mont,jusante=jus,nota=self.nota.text().strip(),composicao=self.composicao)
        p=self.pipes[self.uid_pipe]
        f=self.fracao.value()
        texto=f"EQUIPAMENTO · {ROTULOS_EQUIPAMENTO.get(t,t)} · deslocamento {a['deslocamento_m']:.3f} m · posição adotada no Pipe {a['fracao']:.8g}"
        if t in (*gm.DIRECIONAIS,'HYDRANT','AIR_VALVE') and 0.<f<1.:
            texto+=f"\nPreparação possível com nó na posição adotada e segmentos de {f*p['comprimento_m']:.4g} m e {(1-f)*p['comprimento_m']:.4g} m."
        elif t=='REGISTRO':
            texto+='\nVálvula de isolamento associada ao Pipe, sem divisão.'
        elif 0.<f<1. and t in ('RESERVOIR','TANK'):
            texto+='\nA preparação nativa precisa de um nó topológico na posição. A associação fica pendente.'
        if t in gm.DIRECIONAIS and (not mont or not jus):
            texto+='\nA orientação está pendente. Selecione a entrada e a saída quando forem conhecidas.'
        self.destacar()
        self.status.setText(texto)
        self.gravar_b.setEnabled(True)

    def gravar(self):
        if not self.plano:raise ValueError('Calcule a prévia antes de confirmar a associação.')
        self.salvar_registro(dict(self.itens,**{self.uid_eq:self.plano}))
        t=self.plano['hidraulico']
        self.atualizar_tabela()
        self._invalidar()
        self.assistente.atualizar_campos_equipamento(t,self.equipamentos[self.uid_eq])
        if self.incluir_modelbuilder.isChecked() and t in self.assistente.tipos:
            self.assistente.tipos[t].setChecked(True)
        self.assistente.validar()

    def remover(self,reverter=False):
        if self.uid_eq not in self.itens:raise ValueError('O equipamento selecionado não tem associação editada.')
        itens=dict(self.itens)
        ant=self.anterior() if reverter else {}
        if self.uid_eq in ant:itens[self.uid_eq]=ant[self.uid_eq]
        else:itens.pop(self.uid_eq)
        self.salvar_registro(itens)
        self.editar(self.uid_eq)
        self.atualizar_tabela()
        self.assistente.validar()
