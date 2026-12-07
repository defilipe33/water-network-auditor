"""Consulta das operações por elemento, categoria e fotografia."""

from collections import defaultdict
import json

from qgis.PyQt import sip
from qgis.PyQt.QtCore import Qt,QTimer
from qgis.PyQt.QtWidgets import QComboBox,QDialog,QHBoxLayout,QPlainTextEdit,QVBoxLayout
from qgis.core import QgsCoordinateReferenceSystem,QgsGeometry

from . import intervencoes_gis as motor, persistencia_grafo_gis as pg
from .captura_modelagem_ui import capturar
from .investigacao_gis import geometria
from .mapa_topologia_gis import _ponto,geometria_referencia,pontos_portas
from .modelo_gis_ui import aviso,botao,formulario
from .procedencia_conexoes import nome_conexao
from .tabelas_topologia_gis import TabelaGIS


class IntervencoesGIS(QDialog):
    def __init__(self,pagina,foto,historico,atos,uid=None):
        super().__init__(pagina)
        self.setWindowTitle('Intervenções da rede')
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.resize(900,580)
        self.pagina,self.foto,self.atos=pagina,foto,atos
        self.registros={r['uuid']:r for r in historico}
        self.crs=QgsCoordinateReferenceSystem(foto['crs'])
        self.elementos={r['uid']:r for r in [*foto['tubos'],*foto['nos'],*foto.get('equipamentos',())]}
        self.referencias=defaultdict(list)
        for r in atos:
            for u in r['elementos']:self.referencias[u].append(r)
        self.alvo=uid
        self.capturando=False
        v=QVBoxLayout(self)
        h=foto.get('hipotese') or {}
        v.addWidget(aviso(f"{h.get('nome','Hipótese temporária')} · revisão {h.get('rev','—')[:8]} · execução {foto['uuid'][:8]}"))
        f=formulario(v)
        self.filtro=QComboBox()
        self.filtro.addItem('Todas as categorias',None)
        for k,n in motor.ROTULOS.items():
            if any(r['acao']==k for r in atos):self.filtro.addItem(n,k)
        f.addRow('Categoria',self.filtro)
        faixa=QHBoxLayout();v.addLayout(faixa)
        botao(faixa,'Consultar elemento no mapa',self.mapa)
        botao(faixa,'Limpar seleção',self.todos)
        botao(faixa,'Destacar categoria',self.destacar_categoria)
        botao(faixa,'Abrir revisão…',self.revisar)
        self.tabela=TabelaGIS()
        self.tabela.colunas(('Operação','Procedência','Estado','Revisão','Data','Intervenção'))
        self.tabela.itemSelectionChanged.connect(self.exibir)
        self.tabela.cellDoubleClicked.connect(lambda *_:self.destacar_selecionada())
        v.addWidget(self.tabela,1)
        self.detalhes=QPlainTextEdit();self.detalhes.setReadOnly(True)
        v.addWidget(self.detalhes,1)
        nav=QHBoxLayout();v.addLayout(nav)
        botao(nav,'‹ Anterior',lambda:self.paginar(-1))
        self.info=aviso();nav.addWidget(self.info,1)
        botao(nav,'Próxima ›',lambda:self.paginar(1))
        self.pagina_tabela=0
        self.filtro.currentIndexChanged.connect(lambda *_:self.listar(reiniciar=True))
        self.listar()

    def filtrados(self):
        k=self.filtro.currentData()
        regs=self.referencias[self.alvo] if self.alvo else self.atos
        return [r for r in regs if not k or r['acao']==k]

    def listar(self,reiniciar=False):
        if reiniciar:self.pagina_tabela=0
        rs=self.filtrados()
        ultima=max(0,(len(rs)-1)//200)
        self.pagina_tabela=max(0,min(ultima,self.pagina_tabela))
        n=self.pagina_tabela*200
        self.visiveis=rs[n:n+200]
        self.tabela.blockSignals(True)
        try:
            self.tabela.limpar()
            for r in self.visiveis:
                self.tabela.inserir((motor.ROTULOS.get(r['acao'],r['acao']),r['origem'],r['estado'],
                                    (r.get('revisao') or '')[:8],r.get('data_utc'),r['uid']))
        finally:self.tabela.blockSignals(False)
        self.detalhes.clear()
        self.info.setText(f"{len(rs)} intervenções · página {self.pagina_tabela+1}/{ultima+1}"
                          +(f' · elemento {self.alvo[:12]}' if self.alvo else ''))
        if self.visiveis:self.tabela.selectRow(0)

    def paginar(self,delta):
        self.pagina_tabela+=delta
        self.listar()

    def todos(self):
        self.alvo=None
        self.listar(reiniciar=True)

    def selecionada(self):
        i=self.tabela.currentRow()
        return self.visiveis[i] if 0<=i<len(self.visiveis) else None

    def exibir(self):
        if r:=self.selecionada():
            self.detalhes.setPlainText(json.dumps({k:v for k,v in r.items() if v is not None},
                                                 indent=2,ensure_ascii=False,default=str))

    def geometria(self,u):
        r=self.elementos.get(u)
        if r is not None:
            return r.get('geom') or geometria(r.get('wkb')) or (_ponto(r['xy']) if r.get('xy') else None)
        r=self.registros.get(u)
        if not r or r['tipo'] not in ('CONEXAO','PIPE','ORIGEM'):return None
        g=geometria_referencia(r,self.crs)
        if g is None:
            ts={e['uid']:e for e in self.foto['tubos']}
            pts=pontos_portas(r.get('portas',()),ts)
            if pts:g=QgsGeometry.collectGeometry([_ponto(p) for p in pts])
        return g

    def conferir(self):
        return self.pagina.dados is self.foto and self.pagina._projeto()['uuid']==self.foto['projeto_uid']

    def _destacar(self,rs,aproximar):
        if not self.conferir():self.info.setText('Abra as intervenções da execução ativa.');return
        por_cor=defaultdict(list)
        for r in rs:
            k=('alcance_comum' if r['estado']=='APLICADA' else 'alcance_b' if r['estado'] in
               ('CONFIRMADA','PENDENTE','SUGERIDA') else 'alcance_sem')
            for u in r['elementos']:por_cor[k].append(u)
        gs=defaultdict(list)
        for k,us in por_cor.items():
            for u in dict.fromkeys(us):
                g=self.geometria(u)
                if g is not None:gs[k,g.type()].append(g)
        if not gs:self.info.setText('Geometria indisponível para esta seleção.');return
        self.pagina.central.mapa.destacar_investigacao([(k,QgsGeometry.collectGeometry(rs)) for (k,_),rs in gs.items()],
                                                      self.crs,aproximar,toda_extensao=True)
        self.info.setText('Verde · aplicada | Laranja · decisão ou sugestão | Cinza · revertida ou inválida')

    def destacar_categoria(self):
        self._destacar(self.filtrados(),False)

    def destacar_selecionada(self):
        if r:=self.selecionada():self._destacar([r],True)

    def mapa(self):
        if not self.conferir():return
        def escolher(rs,_):
            self.alvo=rs[0]['uid']
            self.filtro.setCurrentIndex(0)
            self.listar(reiniciar=True)
        elementos=(dict(r,uid=u,geom=g) for u,r in (self.elementos|self.registros).items() if (g:=self.geometria(u)) is not None)
        capturar(self.pagina,self,list(elementos),self.crs,escolher,
                 rotulo=lambda r:nome_conexao(r,r.get('label') or str(r.get('id') or r['uid'][:10])),
                 mensagem='Clique no Pipe, nó, conexão ou equipamento. Esc cancela.',
                 iniciar=lambda:setattr(self,'capturando',True),concluir=self._fim_captura,cancelar=self._fim_captura)

    def _fim_captura(self):
        self.capturando=False

    def revisar(self):
        if not self.conferir() or not (r:=self.selecionada()):return
        ref=self.pagina.registros.get(r['registro'])
        if ref and ref['tipo'] in ('CONEXAO','PIPE'):
            self.pagina._editar_relacao(ref)
            return
        cat=r['acao']
        eq=next((u for u in r['elementos'] if self.elementos.get(u,{}).get('categoria') not in (None,'PIPE','JUNCTION')),None)
        if cat in ('ASSOCIAR_EQUIPAMENTO','REPOSICIONAR_EQUIPAMENTO','ORIENTAR_EQUIPAMENTO',
                   'RECUSAR_ASSOCIACAO','MATERIALIZAR_NO','INVENTARIO_PENDENTE') and eq:
            self._abrir_exportador(lambda a:a.associar_equipamento(eq))
        elif cat in ('ATIVIDADE_PIPE','OMITIR_EXPORTACAO'):
            def abrir(a):
                dlg=a.gerenciar_pipes()
                ids=set(r['elementos'])
                chaves={dlg._chave(p) for p in a.previa['pipes'] if motor.chaves(p)&ids}
                if chaves:dlg._selecionar_chaves(chaves)
            self._abrir_exportador(abrir)
        else:self.info.setText('Confira esta operação na revisão da hipótese ou na fila de correções topológicas.')

    def _abrir_exportador(self,pronto):
        c=self.pagina.central
        if c.abrir_estrutura(foto=self.foto):
            c.estrutura_gis.prever_cadastro_completo(abrir_modelbuilder=True,regra='A_DEFINIR',ao_abrir=pronto)

    def closeEvent(self,evento):
        if self.capturando:self.pagina.cancelar_captura(reabrir=False)
        super().closeEvent(evento)


class IntervencoesGISUI:
    def abrir_intervencoes(self,uid=None):
        if not self.dados or self.central.ocupado():
            self.status.setText('Abra uma execução de conectividade para consultar as intervenções.')
            return
        foto=self.dados
        base=self._base_complementos()
        projeto=self._projeto()['uuid']
        def ler(parar,_):
            rs=pg.revisoes(base,projeto)
            return rs,[*motor.historico(foto,rs,parar),*motor.divisoes_foto(foto,parar)]
        def pronto(dados):
            if self.dados is not foto or self._projeto()['uuid']!=projeto:return
            anterior=getattr(self,'_janela_intervencoes',None)
            if anterior is not None and not sip.isdeleted(anterior):anterior.close()
            self._janela_intervencoes=IntervencoesGIS(self,foto,*dados,uid)
            self._janela_intervencoes.show()
        self._tarefa_cartografica('Consultar intervenções da rede',ler,pronto)
