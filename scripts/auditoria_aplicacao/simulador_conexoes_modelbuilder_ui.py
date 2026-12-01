"""Busca, inspeção e comparação de propostas sem alterar a hipótese."""

from threading import Event

from qgis.PyQt import sip
from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtWidgets import QDialog,QHBoxLayout,QLabel,QPlainTextEdit,QSpinBox,QVBoxLayout

from . import simulador_conexoes_modelbuilder as motor
from .modelo_gis_ui import aviso,botao
from .resolver_conexoes_modelbuilder_ui import nome
from .tabelas_topologia_gis import TabelaGIS


class SolucoesConexoes(QDialog):
    def __init__(self,resolver):
        super().__init__(resolver)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setWindowTitle('Soluções para o conflito topológico')
        self.resize(1110,655)
        self.resolver=resolver
        self.resultado=None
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
        self.tabela=TabelaGIS()
        self.tabela.colunas(('Alternativa','Mantidas','Fora da hipótese','Sem conexão','Situação','Pipes',
                             'Componentes','Críticas L / N','Justificativa'))
        self.tabela.horizontalHeaderItem(5).setToolTip('Quantidade de Pipes físicos com topologia modificada')
        self.tabela.horizontalHeaderItem(7).setToolTip('Críticas na parte investigada / novas na rede')
        for i,w in enumerate((192,67,99,78,190,78,96,116,175)):
            self.tabela.setColumnWidth(i,w)
        self.tabela.itemSelectionChanged.connect(self.selecionar)
        v.addWidget(self.tabela,3)
        self.detalhe=QPlainTextEdit()
        self.detalhe.setReadOnly(True)
        v.addWidget(self.detalhe,2)
        faixa=QHBoxLayout()
        v.addLayout(faixa)
        self.cadeia_b=botao(faixa,'Origem da união',self.mostrar_cadeia)
        self.mapa_b=botao(faixa,'Mostrar proposta no mapa',lambda:resolver._acao(self.mostrar_mapa))
        self.fixar_b=botao(faixa,'Fixar para comparação',self.fixar)
        self.alternar_b=botao(faixa,'Alternar destaque',lambda:resolver._acao(self.alternar))
        faixa=QHBoxLayout()
        v.addLayout(faixa)
        self.usar_b=botao(faixa,'Utilizar esta proposta',lambda:resolver._acao(self.usar))
        botao(faixa,'Voltar',self.close)
        self._acoes(None)

    def iniciar(self):
        d=self.resolver
        if self.evento or d.pagina.central.ocupado():return
        try:
            carregar,executar=d._contexto_simulacao()
            tolerancia,segmentar,correcoes=d._parametros_validacao()
        except (ValueError,OSError,RuntimeError) as erro:
            self.resumo.setText(str(erro))
            return
        foto,analise,pipe=d.foto,d.analise,d.pipe
        conjuntos=tuple(d.assistente.conjuntos.values())
        limite,segundos=self.limite.value(),self.tempo.value()
        evento=Event()
        self.evento=evento
        self.resultado=self.fixa=None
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
                tolerancia=tolerancia,cancelar=cancelado,etapa=etapa,correcoes=correcoes,segmentar=segmentar)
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
        self.resultado=resultado
        alternativas=resultado['alternativas']
        validas=[r for r in alternativas if r['situacao']==motor.VALIDA and r.get('operacoes')]
        self.recomendada=validas[0] if validas else None
        self.tabela.limpar()
        for i,r in enumerate(alternativas):
            r['id']=f'S{i+1:02d}'
            m=r.get('medidas')
            self.tabela.inserir((r['id']+' · '+r['nome'],self._letras(r.get('mantidas',())),
                self._letras(r.get('fora',())),'—',r['situacao'],m['pipes'] if m else None,
                f"{m['separados']} sep. / {m['unidos']} un." if m else None,
                f"{len(r['restantes'])} / {len(r['novas'])}" if m else None,r['mensagem']))
        resumo=f"{resultado['simulacoes']} simulação(ões) iniciada(s) · {len(validas)} alternativa(s) aplicável(is)"
        if self.recomendada:resumo+=f' · {self.recomendada["id"]} tem o menor impacto entre as opções calculadas'
        if resultado['motivo']:resumo+=' · busca parcial por '+resultado['motivo']
        elif resultado['limitada']:resumo+=' · combinação limitada para grupos com mais de cinco ligações elegíveis'
        if resultado['protegidas']:
            resumo+=f" · {resultado['protegidas']} relação(ões) protegida(s) para revisão individual"
        self.resumo.setText(resumo)
        self._acoes(None)
        if alternativas:self.tabela.selectRow(0)

    def _letras(self,ids):
        return ', '.join(self.letras.get(u,u[:8]) for u in sorted(ids,key=lambda u:(self.ordem_letras.get(u,len(self.letras)),u))) or '—'

    def _atual(self):
        i=self.tabela.currentRow()
        if self.resultado is not None and i>=0:
            return self.resultado['alternativas'][i]
        return None

    def _acoes(self,r):
        visual=bool(r and r.get('impacto'))
        self.cadeia_b.setEnabled(bool(self.resultado))
        self.mapa_b.setEnabled(visual)
        self.fixar_b.setEnabled(visual)
        self.alternar_b.setEnabled(visual and self.fixa is not None and r is not self.fixa)
        self.usar_b.setEnabled(bool(r and r['situacao']==motor.VALIDA and r.get('operacoes')))

    def selecionar(self):
        r=self._atual()
        self._mostrando_fixa=False
        self._acoes(r)
        if r is not None:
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
        linhas=['Cadeia de uniões reproduzida pelo motor na fotografia original.']
        partes=self.resolver.analise['tubos']
        def porta(p):
            return f'Junction {p[1]}' if p[0]=='J' else f"{nome(partes.get(p[0],{'uid':p[0]}))} @ {p[1]:.7g}"
        for a,b,tipo,ref in self.resultado['cadeia']:
            origem=motor.UNIOES.get(tipo,tipo)
            detalhe=f'{ref:.6g} m' if isinstance(ref, float) else self.letras.get(ref,str(ref))
            linhas.append(f'{porta(a)} → {porta(b)} · {origem} · {detalhe}')
        if not self.resultado['cadeia']:
            linhas.append('O motor não demonstrou uma cadeia entre as portas deste trecho.')
        self.detalhe.setPlainText('\n'.join(linhas))

    def usar(self):
        r=self._atual()
        if self.usar_b.isEnabled() and self.resolver.utilizar_proposta(r):
            self.close()

    def closeEvent(self,evento):
        self.interromper()
        super().closeEvent(evento)
