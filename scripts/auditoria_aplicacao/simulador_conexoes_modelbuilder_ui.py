"""Busca, inspeção e comparação de propostas sem alterar a hipótese."""

from threading import Event

from qgis.PyQt import sip
from qgis.PyQt.QtCore import QRect,QSize,Qt,QTimer
from qgis.PyQt.QtWidgets import (QComboBox,QDialog,QHBoxLayout,QLabel,QPlainTextEdit,QSpinBox,
                                QStyledItemDelegate,QTabBar,QVBoxLayout)
from qgis.core import QgsGeometry,QgsPointXY

from . import simulador_conexoes_modelbuilder as motor
from .modelo_gis_ui import aviso,botao
from .resolver_conexoes_modelbuilder_ui import nome
from .tabelas_topologia_gis import TabelaGIS
from . import resolver_conexoes_modelbuilder as resolucao


class JustificativaDelegate(QStyledItemDelegate):
    def sizeHint(self,opcao,indice):
        largura=self.parent().columnWidth(indice.column())
        metrica=opcao.fontMetrics
        texto=str(indice.data(Qt.DisplayRole) or '')
        caixa=metrica.boundingRect(QRect(0,0,max(8,largura-14),800),Qt.TextWordWrap,texto)
        return QSize(largura,min(caixa.height(),4*metrica.lineSpacing())+10)


class TabelaSolucoes(TabelaGIS):
    def __init__(self):
        super().__init__()
        self.setWordWrap(True)
        self.setItemDelegateForColumn(8,JustificativaDelegate(self))
        self._ajuste=QTimer(self)
        self._ajuste.setSingleShot(True)
        self._ajuste.timeout.connect(self.resizeRowsToContents)
        self.horizontalHeader().sectionResized.connect(self.agendar_altura)

    def agendar_altura(self,*_):
        self._ajuste.start(35)

    def resizeEvent(self,evento):
        super().resizeEvent(evento)
        self.agendar_altura()


class SolucoesConexoes(QDialog):
    def __init__(self,resolver):
        super().__init__(resolver)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setWindowTitle('Soluções para o conflito topológico')
        self.resize(1110,655)
        self.resolver=resolver
        self.resultado=None
        self.primeira=None
        self.visiveis=[]
        self.evento=None
        self.fixa=None
        self._mostrando_fixa=False
        self.letras={x['registro']['uuid']:x['letra'] for x in resolver.ligacoes}
        self.ordem_letras={u:i for i,u in enumerate(self.letras)}
        v=QVBoxLayout(self)
        v.addWidget(aviso('As propostas comparam a conectividade GIS. Revise a evidência física antes de escolher uma.'))
        controles=QHBoxLayout()
        v.addLayout(controles)
        controles.addWidget(QLabel('Simulações'))
        self.limite=QSpinBox()
        self.limite.setRange(1,128)
        self.limite.setValue(40)
        controles.addWidget(self.limite)
        controles.addWidget(QLabel('Tempo de busca'))
        self.tempo=QSpinBox()
        self.tempo.setRange(1,600)
        self.tempo.setValue(45)
        self.tempo.setSuffix(' s')
        controles.addWidget(self.tempo)
        self.buscar_b=botao(controles,'Buscar com estes limites',lambda:resolver._acao(self.iniciar))
        self.cancelar_b=botao(controles,'Interromper busca',self.interromper)
        self.cancelar_b.setEnabled(False)
        controles.addStretch()
        self.resumo=aviso('Pronto para buscar.')
        v.addWidget(self.resumo)
        self.abas=QTabBar()
        self.abas.setExpanding(False)
        for texto in ('Soluções aplicáveis','Alternativas com restrições','Simulações diagnósticas','Relações protegidas'):
            self.abas.addTab(texto)
        self.abas.currentChanged.connect(self.filtrar)
        v.addWidget(self.abas)
        self.tabela=TabelaSolucoes()
        self._colunas()
        self.tabela.itemSelectionChanged.connect(self.selecionar)
        self.tabela.cellDoubleClicked.connect(lambda *_:resolver._acao(
            self.abrir_protegida if self.abas.currentIndex()==3 else self.mostrar_mapa))
        v.addWidget(self.tabela,3)
        self.detalhe=QPlainTextEdit()
        self.detalhe.setReadOnly(True)
        v.addWidget(self.detalhe,2)
        faixa=QHBoxLayout()
        v.addLayout(faixa)
        self.cadeia_b=botao(faixa,'Origem da união',self.mostrar_cadeia)
        self.resumo_b=botao(faixa,'Resumo da busca',self.mostrar_resumo)
        self.mapa_b=botao(faixa,'Mostrar proposta no mapa',lambda:resolver._acao(self.mostrar_mapa))
        self.fixar_b=botao(faixa,'Fixar para comparação',self.fixar)
        self.alternar_b=botao(faixa,'Alternar destaque',lambda:resolver._acao(self.alternar))
        faixa_cadeia=QHBoxLayout()
        v.addLayout(faixa_cadeia)
        self.referencia=QComboBox()
        self.referencia.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.referencia.setMinimumContentsLength(20)
        faixa_cadeia.addWidget(self.referencia,1)
        self.localizar_uniao_b=botao(faixa_cadeia,'Localizar união',lambda:resolver._acao(self.localizar_uniao))
        self.abrir_relacao_b=botao(faixa_cadeia,'Abrir relação',lambda:resolver._acao(self.abrir_referencia))
        self.referencia.currentIndexChanged.connect(self._referencia_mudou)
        for w in (self.referencia,self.localizar_uniao_b,self.abrir_relacao_b):w.hide()
        faixa=QHBoxLayout()
        v.addLayout(faixa)
        self.usar_b=botao(faixa,'Utilizar esta proposta',lambda:resolver._acao(self.usar))
        self.investigar_b=botao(faixa,'Investigar outras possibilidades',lambda:resolver._acao(
            lambda:self.iniciar(investigar=True)))
        if (resolver.correcao._atual()[1]['codigo']=='ANEL_MESMO_NO'
                or resolver.pipe.get('natureza')=='DIVISAO_VIRTUAL' and resolver.pipe['no_a']==resolver.pipe['no_b']):
            botao(faixa,'Prévia de materialização',lambda:resolver._acao(self.previa_anel))
        botao(faixa,'Voltar',self.close)
        self._acoes(None)

    def _colunas(self):
        if self.abas.currentIndex()==3:
            if self.tabela._titulos[0:1]==('Ligação',):return
            self.tabela.colunas(('Ligação','Participação','Motivos da proteção','Origem da união'))
            for i,w in enumerate((84,160,440,210)):
                self.tabela.setColumnWidth(i,w)
        elif self.tabela._titulos[0:1]!=('Alternativa',):
            self.tabela.colunas(('Alternativa','Mantidas','Fora da hipótese','Sem conexão','Situação','Pipes',
                                'Componentes','Críticas L / N','Justificativa'))
            self.tabela.horizontalHeaderItem(5).setToolTip('Quantidade de Pipes físicos com topologia modificada')
            self.tabela.horizontalHeaderItem(7).setToolTip('Críticas na parte investigada / novas na rede')
            for i,w in enumerate((166,62,102,84,157,55,82,91,290)):
                self.tabela.setColumnWidth(i,w)

    def iniciar(self,investigar=False):
        d=self.resolver
        if self.evento or d.pagina.central.ocupado():return
        try:
            carregar,executar=d._contexto_simulacao()
            tolerancia,segmentar,correcoes=d._parametros_validacao()
        except (ValueError,OSError,RuntimeError) as erro:
            self.resumo.setText(str(erro))
            return
        foto,analise,pipe=d.foto,d.analise,d.pipe
        edicoes={u:p for u,p in d.edicoes.items() if investigar and
                 d.escolhas[u].currentData() in (resolucao.MANTER,resolucao.REJEITAR)}
        revisadas={u:c.currentData() for u,c in d.escolhas.items() if investigar and
                   c.currentData()!=d.decisoes_iniciais[u]}
        conjuntos=tuple(d.assistente.conjuntos.values())
        limite,segundos=self.limite.value(),self.tempo.value()
        evento=Event()
        self.evento=evento
        self.resultado=self.fixa=None
        self.visiveis=[]
        if not investigar:self.primeira=None
        self._ocultar_referencias()
        self.tabela.limpar()
        self.detalhe.clear()
        self._acoes(None)
        self.buscar_b.setEnabled(False)
        self.cancelar_b.setEnabled(True)
        self.resumo.setText('Lendo as fontes da fotografia e simulando alternativas em memória…')
        def trabalho(parar,etapa):
            def cancelado():
                return evento.is_set() or (parar and parar())
            inv=carregar(cancelado,etapa)
            def calcular(parametros,participantes,parar_simulacao,registrar):
                return executar(inv,parametros,participantes,parar_simulacao,registrar=registrar)
            return motor.buscar(foto,analise,pipe,conjuntos,calcular,limite=limite,segundos=segundos,
                tolerancia=tolerancia,cancelar=cancelado,etapa=etapa,correcoes=correcoes,segmentar=segmentar,
                investigar=investigar,edicoes=edicoes,revisadas=revisadas)
        def pronto(resultado):
            if not sip.isdeleted(self) and d.pagina.foto is foto:
                self.preencher(resultado)
        worker=d.pagina._tarefa_cartografica('Buscar soluções para o conflito GIS',trabalho,pronto)
        if worker:
            def concluir():
                if not sip.isdeleted(self):
                    self.evento=None
                    self.buscar_b.setEnabled(True)
                    self.cancelar_b.setEnabled(False)
                    if self.resultado is None:
                        self.resumo.setText(d.pagina.status.text() or 'Busca interrompida.')
                    else:
                        self.selecionar()
                    self._acoes(self._atual())
            worker.finished.connect(concluir)
        else:
            self.evento=None
            self.buscar_b.setEnabled(True)
            self.cancelar_b.setEnabled(False)

    def interromper(self):
        if self.evento:
            self.evento.set()
            self.cancelar_b.setEnabled(False)
            self.resumo.setText('Interrompendo a busca. As alternativas concluídas continuarão disponíveis.')

    def preencher(self,resultado):
        if not resultado['investigacao']:self.primeira=resultado
        self.resultado=resultado
        alternativas=resultado['alternativas']
        validas=[r for r in alternativas if motor.aplicavel(r)]
        self.recomendada=validas[0] if validas else None
        for i,r in enumerate(alternativas):
            r['id']=f"{'I' if resultado['investigacao'] else 'S'}{i+1:02d}"
        self.abas.setCurrentIndex(0)
        self.filtrar()
        resumo=f"{resultado['concluidas']} simulações concluídas · {len(validas)} aplicáveis"
        if self.recomendada:resumo+=f' · {self.recomendada["id"]} tem o menor impacto entre as opções calculadas'
        else:resumo+=' · nenhuma solução encontrada entre as alternativas testadas'
        if resultado['motivo']:resumo+=' · busca parcial por '+resultado['motivo']
        self.resumo.setText(resumo)
        if not validas:self.mostrar_resumo()

    def filtrar(self,*_):
        if self.resultado is None:return
        categoria=self.abas.currentIndex()
        r=self.resultado
        alternativas=r['alternativas']
        anteriores=self.primeira['alternativas'] if self.primeira is not None and self.primeira is not r else []
        if categoria==0:
            linhas=[x for x in alternativas if motor.aplicavel(x)]
        elif categoria==1:
            linhas=[x for x in (*alternativas,*anteriores) if not motor.aplicavel(x) and not x.get('diagnostico')]
        elif categoria==2:
            linhas=[x for x in (*alternativas,*anteriores) if x.get('diagnostico')]
        else:
            linhas=r['protecao']
        self.tabela.blockSignals(True)
        try:
            self._colunas()
            self.tabela.limpar()
            self.visiveis=linhas
            for x in linhas:
                if categoria==3:
                    papel='Na cadeia entre as pontas' if x['cadeia'] else 'No mesmo nó' if x['mesmo_no'] else 'Fora da cadeia reproduzida'
                    self.tabela.inserir((x['letra'],x['situacao'].replace('_',' ').capitalize(),', '.join(x['motivos']),papel))
                    continue
                m=x.get('medidas')
                rejeitadas=[u for u,op in x['escolhas'].items() if op==resolucao.REJEITAR]
                self.tabela.inserir((x['id']+' · '+x['nome'],self._letras(x.get('mantidas',())),
                    self._letras(x.get('fora',())),self._letras(rejeitadas),x['situacao'],m['pipes'] if m else None,
                    f"{m['separados']} sep. / {m['unidos']} un." if m else None,
                    f"{len(x['restantes'])} / {len(x['novas'])}" if m else None,x['mensagem']))
            if linhas:self.tabela.selectRow(0)
        finally:
            self.tabela.blockSignals(False)
        self.tabela.agendar_altura()
        self.selecionar()
        if not linhas:self.mostrar_resumo()

    def mostrar_resumo(self):
        if not self.resultado:return
        r=self.resultado
        refs=(*r['alternativas'],*(self.primeira['alternativas'] if self.primeira and self.primeira is not r else ()))
        motivos={}
        for p in r['protecao']:
            for motivo in p['motivos']:motivos[motivo]=motivos.get(motivo,0)+1
        texto=[f"{r['concluidas']} simulações concluídas de {r['simulacoes']} iniciadas · {r['elegiveis']} relações elegíveis · "
               f"{r['protegidas']} protegidas",*(f'• {m} · {n}' for m,n in motivos.items())]
        if not any(motor.aplicavel(x) for x in refs):
            texto.append('Nenhuma solução encontrada entre as alternativas testadas.')
            if any(motor.passivel_de_revisao(x) for x in refs):
                texto.append('Há propostas sem novas críticas com perda de todas as origens conhecidas em parte da rede. '
                             'Confira Alternativas com restrições antes de decidir.')
        if r['exaustiva']:
            texto.append('Subconjuntos elegíveis concluídos no espaço da busca inicial. Outras revisões da rede continuam possíveis.')
        else:
            texto.append('Busca não exaustiva'+(f" · {r['motivo']}" if r['motivo'] else ' · combinações localizadas ou reduzidas')+'.')
        tipos=list(dict.fromkeys(motor.UNIOES.get(t,t) for _,_,t,_ in r['unioes_no']))
        if tipos:texto.append('Regras encontradas no nó · '+', '.join(tipos))
        for k,rotulo in (('restantes','Críticas remanescentes'),('novas','Críticas novas')):
            pendencias=list(dict.fromkeys(f"{p.get('gis_id') or p.get('parte') or p['uid']} · {p['motivo']}"
                                         for x in refs for p in x.get(k,())))
            texto.append(f'{rotulo} · {len(pendencias)} registro(s) distinto(s) nas tentativas')
            texto.extend('• '+p for p in pendencias[:5])
        texto.append('Próximos passos · confira a origem da união e as relações protegidas. Teste exceções locais ou posições revisadas.')
        if self.resolver.pipe.get('no_a')==self.resolver.pipe.get('no_b'):
            texto.append('Para anéis ou microsegmentos virtuais com pontas no mesmo nó, confira a prévia de materialização. '
                         'Geometrias degeneradas ou referências não verificadas exigem revisão antes da exportação completa.')
        self.detalhe.setPlainText('\n'.join(texto))

    def _letras(self,ids):
        return ', '.join(self.letras.get(u,u[:8]) for u in sorted(ids,key=lambda u:(self.ordem_letras.get(u,len(self.letras)),u))) or '—'

    def _atual(self):
        i=self.tabela.currentRow()
        if 0<=i<len(self.visiveis):
            return self.visiveis[i]
        return None

    def _acoes(self,r):
        visual=bool(r and r.get('impacto'))
        self.cadeia_b.setEnabled(bool(self.resultado))
        self.resumo_b.setEnabled(bool(self.resultado))
        self.investigar_b.setEnabled(bool(self.resultado) and not self.evento)
        self.mapa_b.setEnabled(visual)
        self.fixar_b.setEnabled(visual)
        self.alternar_b.setEnabled(visual and self.fixa is not None and r is not self.fixa)
        pode_revisar=bool(r and motor.passivel_de_revisao(r))
        self.usar_b.setEnabled(pode_revisar)
        self.usar_b.setText('Revisar esta proposta' if pode_revisar and not motor.aplicavel(r) else 'Utilizar esta proposta')

    def selecionar(self):
        r=self._atual()
        self._mostrando_fixa=False
        self._ocultar_referencias()
        self._acoes(r)
        if r is not None:
            if self.abas.currentIndex()==3:
                self.detalhe.setPlainText('\n'.join([r['letra']+' · '+', '.join(r['motivos']),*r['detalhes'],
                    'Duplo clique abre a relação com mapa, histórico, revisão de posição e decisão.',
                    'Para uma revisão divergente, consulte a revisão vigente na Conectividade e execute uma hipótese atualizada.']))
                return
            self._detalhar(r)
            if not self.evento:
                self.resolver._acao(lambda:self.mostrar_mapa(aproximar=True))

    def _detalhar(self,r):
        texto=self._detalhes(r)
        if self.fixa is not None and self.fixa is not r:
            exibida=self.fixa if self._mostrando_fixa else r
            texto=(f"Em comparação · {r['id']} e {self.fixa['id']} · mapa {exibida['id']}\n\n"
                   +texto+'\n\n'+self._detalhes(self.fixa))
        self.detalhe.setPlainText(texto)

    def _detalhes(self,r):
        texto=[f"{r['id']} · {r['nome']}",r['mensagem']]
        if r is self.recomendada:
            texto.append('Prioridade entre as alternativas calculadas. Critérios em ordem de decisão: críticas novas, '
                         'relações verificadas, acesso às origens, componentes, relações e segmentos alterados.')
        if m:=r.get('medidas'):
            i=r['impacto']
            nomes={p['uuid']:p.get('nome') or p['uuid'][:8] for p in self.resolver.foto.get('participantes',())
                   if p['tipo']=='ORIGEM'}
            texto.extend((f"{len(i['novos_nos'])} nós criados · {len(i['removidos_nos'])} substituídos ou removidos · "
                          f"{m['segmentos_criados']} segmentos criados · {m['segmentos_removidos']} removidos",
                          f"{m['perda_m']:.2f} m perderiam acesso a pelo menos uma origem · "
                          f"{len(m['ganhou_origens'])} parte(s) ganhariam acesso",
                          f"Ligações verificadas alteradas · {self._letras(r['verificadas'])}",
                          f"Equipamentos para conferir · {', '.join(nome(e) for e in i['equipamentos']) or '—'}",
                          f"Selection Sets para conferir · {', '.join(i['conjuntos']) or '—'}",
                          f"{r['total_criticas']} crítica(s) no grafo proposto · {len(r['restantes'])} na parte investigada"))
            for chave,rotulo in (('origens_perdidas','Acesso perdido'),('origens_ganhas','Acesso ganho')):
                if m[chave]:
                    texto.append(rotulo+' · '+', '.join(f'{nomes.get(u,u[:8])} ({n} partes)'
                                                        for u,n in sorted(m[chave].items())))
            for titulo,pendencias in (('Na parte investigada',r['restantes']),('Novas na rede',r['novas']),
                                      ('Novo aviso',r['avisos'])):
                for p in pendencias[:12]:
                    texto.append(f"{titulo} · {p.get('gis_id') or p.get('parte') or p['uid']} · {p['motivo']}")
                if len(pendencias)>12:texto.append(f'{len(pendencias)-12} outra(s) crítica(s) nesta lista')
            if r['incompativeis']:texto.append('Referências sem aplicação · '+self._letras(r['incompativeis']))
        if r.get('operacoes'):
            texto.append('A aplicação exige nova execução e validação do cadastro completo.')
        return '\n'.join(texto)

    def mostrar_mapa(self,aproximar=True):
        r=self.fixa if self._mostrando_fixa else self._atual()
        if r and r.get('impacto'):
            self.resolver.pintar_previa(r['impacto'],proposta=r,aproximar=aproximar)

    def fixar(self):
        r=self._atual()
        self.fixa=None if r is self.fixa else r
        self.fixar_b.setText('Fixar para comparação' if not self.fixa else 'Fixado · '+self.fixa['id'])
        self.selecionar()

    def alternar(self):
        if self.fixa is None or self.fixa is self._atual():return
        self._mostrando_fixa=not self._mostrando_fixa
        self._detalhar(self._atual())
        self.mostrar_mapa(aproximar=False)

    def mostrar_cadeia(self):
        if not self.resultado:return
        linhas=['Cadeia entre as pontas e outras uniões no mesmo nó da fotografia.']
        partes=self.resolver.analise['tubos']
        tocadas=self.resultado['cadeia']
        def chave(e):
            a,b,tipo,ref=e
            return frozenset((a,b)),tipo,ref
        chaves={chave(e) for e in tocadas}
        unioes=[(e,True) for e in tocadas]
        unioes.extend((e,False) for e in self.resultado['unioes_no'] if chave(e) not in chaves)
        def porta(p):
            return f'Junction {p[1]}' if p[0]=='J' else f"{nome(partes.get(p[0],{'uid':p[0]}))} @ {p[1]:.7g}"
        self.referencia.clear()
        for i,((a,b,tipo,ref),caminho) in enumerate(unioes,1):
            origem=motor.UNIOES.get(tipo,tipo)
            detalhe=f'{ref:.6g} m' if isinstance(ref, float) else self.letras.get(ref,str(ref))
            texto=f'{i:02d} · {origem} · {porta(a)} → {porta(b)} · {detalhe}'
            linhas.append(('Na cadeia · ' if caminho else 'Mesmo nó · ')+texto)
            self.referencia.addItem(texto,(a,b,tipo,ref))
        if not self.resultado['cadeia']:
            linhas.append('O motor não demonstrou uma cadeia entre as portas deste trecho.')
        if unioes:
            for w in (self.referencia,self.localizar_uniao_b,self.abrir_relacao_b):w.show()
            self._referencia_mudou()
        self.detalhe.setPlainText('\n'.join(linhas))

    def _ocultar_referencias(self):
        for w in (self.referencia,self.localizar_uniao_b,self.abrir_relacao_b):w.hide()

    def _referencia_mudou(self,*_):
        item=self.referencia.currentData()
        self.abrir_relacao_b.setEnabled(bool(item and item[3] in self.letras))

    def localizar_uniao(self):
        d=self.resolver
        if (item:=self.referencia.currentData()) is None:return
        pontos=[]
        for u,f in item[:2]:
            xy=self.resultado['ancoras'].get(f) if u=='J' else resolucao._ponto(d.analise['tubos'],(u,f))
            if xy is not None:pontos.append(('local',QgsGeometry.fromPointXY(QgsPointXY(*xy))))
        if pontos:
            d.pagina.central.mapa.destacar_investigacao(pontos,d.pagina.crs_foto,True)

    def abrir_referencia(self):
        if (item:=self.referencia.currentData()) is not None:
            self.resolver.abrir_ligacao(item[3])
            self.hide()

    def abrir_protegida(self):
        if (r:=self._atual()) is not None:
            self.resolver.abrir_ligacao(r['uuid'])
            self.hide()

    def previa_anel(self):
        correcao=self.resolver.correcao
        correcao._acao(correcao.preview)
        correcao.raise_()
        self.hide()

    def usar(self):
        r=self._atual()
        if self.usar_b.isEnabled() and self.resolver.utilizar_proposta(r):
            self.close()

    def closeEvent(self,evento):
        self.interromper()
        super().closeEvent(evento)
