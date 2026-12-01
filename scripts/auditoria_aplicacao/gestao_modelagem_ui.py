"""Edição cartográfica do uso de Pipes e dos vínculos de equipamentos."""

from collections import Counter
import json
import sqlite3

from qgis.PyQt import sip
from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtWidgets import (QAbstractItemView,QCheckBox,QComboBox,QDialog,QDoubleSpinBox,QHBoxLayout,
    QInputDialog,QLineEdit,QMessageBox,QVBoxLayout)
from qgis.core import QgsGeometry,QgsPointXY

from . import gestao_modelagem as gm
from . import persistencia_grafo_gis as pg
from .investigacao_gis import geometria
from .mapa_topologia_gis import IndiceSelecao,_transformar,escolher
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

    def escolher_mapa(self,elementos,receber,*,muitos=False):
        d=self.pagina
        referencias=[dict(r,wkb=r['wkb'].hex()) if isinstance(r.get('wkb'),bytes) else r for r in elementos]
        def pronto(indice):
            if sip.isdeleted(self):return
            canvas=d.app.iface.mapCanvas()
            crs=canvas.mapSettings().destinationCrs()
            self.capturando=True
            self.hide()
            d._mensagem_captura('Clique nos Pipes. Botão direito conclui.' if muitos else 'Clique no elemento ou posição. Esc cancela.')
            def voltar():
                if not sip.isdeleted(self):
                    self.capturando=False
                    self.show()
                    self.raise_()
            def clique(p,sair):
                g=_transformar(QgsGeometry.fromPointXY(p),crs,d.crs_foto)
                outro=_transformar(QgsGeometry.fromPointXY(QgsPointXY(p.x()+8*canvas.mapUnitsPerPixel(),p.y())),crs,d.crs_foto)
                alvo=escolher(d,indice.consultar(g,max(.001,abs(g.asPoint().distance(outro.asPoint())))),
                              lambda r:f"{gm.nome(r[2])} · {r[2].get('camada','')} · {r[1][:8]}")
                if alvo:
                    receber(alvo[2],g)
                    if not muitos:sair(True)
            if not d.iniciar_ferramenta(clique,voltar,voltar):voltar()
        d._tarefa_cartografica('Indexando elementos para seleção no mapa',lambda p,_:IndiceSelecao(referencias,p),pronto)

    def closeEvent(self,evento):
        if self.capturando:self.pagina.cancelar_captura(reabrir=False)
        super().closeEvent(evento)


class UsoPipes(EdicaoModelagem):
    def __init__(self,assistente):
        super().__init__(assistente,gm.USO,'Gerenciar utilização das tubulações')
        self.pipes=assistente.previa['pipes']
        self.todos={p['uid']:p for p in self.pipes}
        self.adicionados=set()
        self.linhas=[]
        v=self.v
        v.addWidget(aviso('Função, atividade pretendida e participação na hipótese são decisões independentes.'))
        self.pesquisa=QLineEdit()
        self.pesquisa.setPlaceholderText('Filtrar pelo ID GIS, Label, identidade ou camada')
        self.pesquisa.textChanged.connect(self.atualizar)
        v.addWidget(self.pesquisa)
        self.segmento=QCheckBox('Registrar exceções de função e atividade por segmento')
        v.addWidget(self.segmento)
        self.segmento.toggled.connect(self.atualizar)
        faixa=QHBoxLayout()
        v.addLayout(faixa)
        botao(faixa,'Adicionar pelo mapa',lambda:self.acao(self.mapa))
        botao(faixa,'Adicionar seleção QGIS',lambda:self.acao(self.selecao_qgis))
        botao(faixa,'Adicionar pelo filtro',lambda:self.acao(self.filtrar))
        botao(faixa,'Destacar classificações',lambda:self.acao(self.destacar_classificacoes))
        self.tabela=TabelaGIS()
        self.tabela.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.tabela.colunas(('ID GIS','Label','UID','Camada','Função','Atividade','Na hipótese',
                             'Participação pretendida','Justificativa','Data / revisão'))
        self.tabela.cellDoubleClicked.connect(lambda i,_:self.acao(lambda:self.destacar([self.linhas[i]])))
        self.tabela.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tabela.customContextMenuRequested.connect(self.menu)
        v.addWidget(self.tabela,1)
        f=formulario(v)
        self.funcao=_combo((k,ROTULOS_USO[k]) for k in gm.FUNCOES)
        self.atividade=_combo((k,ROTULOS_USO[k]) for k in gm.ATIVIDADES)
        self.participacao=_combo((k,ROTULOS_USO[k]) for k in gm.PARTICIPACAO)
        self.nota=QLineEdit()
        self.segmento.toggled.connect(self._trocar_modo)
        f.addRow('Função da seleção',self.funcao)
        f.addRow('Atividade pretendida',self.atividade)
        f.addRow('Participação pretendida',self.participacao)
        f.addRow('Justificativa',self.nota)
        faixa=QHBoxLayout()
        v.addLayout(faixa)
        botao(faixa,'Gravar decisões da seleção',lambda:self.acao(self.gravar))
        botao(faixa,'Criar conjuntos',lambda:self.acao(self.criar_conjuntos))
        botao(faixa,'Aplicar participação em hipótese derivada',lambda:self.acao(self.derivar))
        v.addWidget(self.status)
        self.atualizar()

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
        chaves=(self.adicionados|self.itens.keys())&ps.keys()
        self.linhas=sorted(chaves,key=lambda u:(gm.nome(ps[u]),u))[:500]
        self.tabela.limpar()
        for u in self.linhas:
            p=ps[u]
            d=self.itens.get(u,{})
            estados=[d.get('funcao') or p.get('funcao'),d.get('atividade') or p.get('atividade'),
                     p['participacao'],d.get('participacao')]
            self.tabela.inserir((p.get('gis_id'),p.get('label'),u,p.get('camada'),
                *(ROTULOS_USO.get(v,v) for v in estados),
                d.get('nota'),(self.revisao.get('data_utc','')[:16]+' · '+self.revisao.get('rev','')[:8]) if d else None))
        ausentes=len(set(self.itens)-{p[k] for p in self.pipes for k in ('uid','original')})
        self.status.setText(f'{len(self.linhas)} de {len(chaves)} correspondências · {len(self.itens)} decisões gravadas'
                            + (f' · {ausentes} referências fora do inventário atual' if ausentes else ''))

    def _selecionados(self):
        ids={self.linhas[i.row()] for i in self.tabela.selectionModel().selectedRows()}
        if not ids:raise ValueError('Selecione um ou mais registros na tabela.')
        return ids

    def adicionar(self,chaves):
        self.adicionados.update(chaves)
        self.atualizar()

    def mapa(self):
        self.escolher_mapa(self.pipes,lambda p,_:self.adicionar([self._chave(p)]),muitos=True)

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

    def gravar(self):
        fonte=self._correspondencias()
        itens=dict(self.itens)
        for u in self._selecionados():
            p=fonte[u]
            d=dict(original=p['original'],funcao=self.funcao.currentData(),atividade=self.atividade.currentData(),
                   participacao=self.participacao.currentData(),nota=self.nota.text().strip())
            if self.segmento.isChecked():d.update(parte=p['parte'],intervalo=[p['inicio'],p['fim']])
            itens[u]=d
        self.salvar_registro(itens)
        self.atualizar()

    def desfazer(self,reverter=False):
        ant=self.anterior() if reverter else {}
        itens=dict(self.itens)
        for u in self._selecionados():
            if u in ant:itens[u]=ant[u]
            else:itens.pop(u,None)
        self.salvar_registro(itens)
        self.atualizar()

    def menu(self,ponto):
        from qgis.PyQt.QtWidgets import QMenu
        menu=QMenu(self)
        for texto,fn in (('Aproximar seleção',lambda:self.destacar(self._selecionados())),
                         ('Reverter decisão anterior',lambda:self.desfazer(True)),
                         ('Remover decisão atual',self.desfazer)):
            menu.addAction(texto,lambda _,f=fn:self.acao(f))
        menu.exec_(self.tabela.viewport().mapToGlobal(ponto))

    def destacar(self,chaves):
        alvos=set(chaves)
        self.pagina.central.mapa.destacar_investigacao(
            [('tubo',linha(p)) for p in self.pipes if self._chave(p) in alvos],self.pagina.crs_foto,True)

    def destacar_classificacoes(self):
        d=gm.classificar(self.assistente.previa,self.revisao)
        self.pagina.central.mapa.destacar_investigacao(
            [('uso_'+p['funcao'],linha(p)) for p in d['pipes'] if p.get('uso_pipe_rev')],self.pagina.crs_foto,True)
        self.status.setText('Azul · distribuição. Verde · adução. Laranja · recalque. Roxo · outra. Cinza · a definir.')

    def criar_conjuntos(self):
        previa=gm.classificar(self.assistente.previa,self.revisao)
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
        if QMessageBox.question(self,'Criar hipótese derivada',
            f'A nova hipótese terá {n} Pipes físicos explicitamente excluídos. Continuar?',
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
        botao(acoes,'Pipe no mapa',lambda:self.acao(self.pipe_mapa))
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
