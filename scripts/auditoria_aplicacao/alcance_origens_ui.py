"""Consulta cartográfica do alcance potencial em uma execução salva."""

from qgis.PyQt import sip
from qgis.PyQt.QtCore import Qt,QTimer
from qgis.PyQt.QtWidgets import QComboBox,QDialog,QHBoxLayout,QVBoxLayout
from qgis.core import QgsCoordinateReferenceSystem,QgsGeometry

from .alcance_origens_gis import AlcanceOrigens,LEGENDA
from .captura_modelagem_ui import capturar
from .mapa_topologia_gis import _ponto, geometria_referencia, pontos_portas
from .modelo_gis_ui import aviso,botao,formulario


class ConsultaAlcance(QDialog):
    def __init__(self,pagina,indice):
        super().__init__(pagina)
        self.setWindowTitle('Alcance estrutural potencial')
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.resize(590,340)
        self.pagina,self.indice,self.foto=pagina,indice,indice.foto
        self.crs=QgsCoordinateReferenceSystem(self.foto['crs'])
        v=QVBoxLayout(self)
        self.contexto=aviso()
        v.addWidget(self.contexto)
        form=formulario(v)
        self.modo=QComboBox()
        for k,n in [('UMA','Uma origem'),('DUAS','Comparar duas origens'),('TODAS','Todas as origens')]:
            self.modo.addItem(n,k)
        self.a,self.b=QComboBox(),QComboBox()
        self.registros=dict(indice.origens)
        for u,r in pagina.registros.items():
            if r['tipo']=='ORIGEM':self.registros.setdefault(u,r)
        for e in self.foto.get('equipamentos',()):
            if e['categoria'] in ('RESERVOIR','TANK','ENTRADA') and not any(
                    r.get('equipamento')==e['uid'] for r in self.registros.values()):
                self.registros[e['uid']]=dict(e,nome=e.get('label') or str(e.get('id') or e['uid'][:8]),
                                               crs=self.foto['crs'],tipo='EQUIPAMENTO')
        for cb in (self.a,self.b):
            cb.addItem('Escolher origem',None)
            for u in sorted(self.registros,key=lambda u:(u not in indice.validas,self.nome(u),u)):
                cb.addItem(self.nome(u)+(' · fora do alcance da execução' if u not in indice.validas else ''),u)
        self.a.setCurrentIndex(1 if self.a.count()>1 else 0)
        self.b.setCurrentIndex(2 if self.b.count()>2 else 0)
        form.addRow('Consulta',self.modo)
        form.addRow('Origem A',self.a)
        form.addRow('Origem B',self.b)
        faixa=QHBoxLayout()
        v.addLayout(faixa)
        botao(faixa,'Escolher A no mapa',lambda:self.acao(lambda:self.mapa(self.a)))
        self.mapa_b=botao(faixa,'Escolher B no mapa',lambda:self.acao(lambda:self.mapa(self.b)))
        botao(faixa,'Revisar origem A…',lambda:self.acao(lambda:self.revisar(self.a)))
        self.revisar_b=botao(faixa,'Revisar origem B…',lambda:self.acao(lambda:self.revisar(self.b)))
        botao(faixa,'Enquadrar',pagina.central.mapa.aproximar)
        self.resumo=aviso()
        v.addWidget(self.resumo)
        v.addWidget(aviso('O alcance estrutural descreve caminhos possíveis sob a hipótese salva. '
                          'O abastecimento efetivo depende das condições hidráulicas e operacionais.'))
        for cb in (self.modo,self.a,self.b):cb.currentIndexChanged.connect(lambda *_:self.acao(self.atualizar))
        self.capturando=False
        self.acao(self.atualizar)

    def nome(self,u):
        r=self.registros.get(u,{})
        return str(r.get('nome') or r.get('label') or u)+' · '+str(r.get('categoria') or r.get('tipo') or 'Origem')

    def acao(self,fn):
        try:
            if self.pagina.dados is not self.foto or self.pagina._projeto()['uuid']!=self.foto['projeto_uid']:
                raise ValueError('Abra a consulta a partir da execução ativa.')
            fn()
        except (ValueError,RuntimeError) as erro:self.resumo.setText(str(erro))

    def mapa(self,combo):
        rs=[]
        for u,r in self.registros.items():
            g=geometria_referencia(r,self.crs)
            if g is None:
                pts=pontos_portas(r.get('portas',()),self.indice.tubos)
                if pts:g=_ponto(pts[0])
            if g is not None:rs.append(dict(r,uid=u,geom=g))
        if not rs:raise ValueError('Cadastre uma origem e indique sua posição para consultá-la pelo mapa.')
        capturar(self.pagina,self,rs,self.crs,lambda dados,_:combo.setCurrentIndex(combo.findData(dados[0]['uid'])),
                 rotulo=lambda r:self.nome(r['uid']),mensagem='Clique no reservatório ou origem. Esc cancela.',
                 iniciar=lambda:setattr(self,'capturando',True),concluir=self._fim_captura,cancelar=self._fim_captura)

    def _fim_captura(self):
        self.capturando=False

    def revisar(self,combo):
        u=combo.currentData()
        if not u:raise ValueError('Escolha uma origem.')
        r=self.pagina.registros.get(u,self.indice.origens.get(u))
        if r:self.pagina.editar('ORIGEM',anterior=r)
        elif e:=self.registros.get(u):
            g=geometria_referencia(e,self.crs)
            if g and g.type()==0 and not g.isMultipart():
                pt=g.asPoint()
                self.pagina.editar('ORIGEM',ponto=dict(xy=[pt.x(),pt.y()],crs=self.foto['crs'],equipamento=u))

    def atualizar(self):
        m=self.modo.currentData()
        self.a.setEnabled(m!='TODAS')
        for w in (self.b,self.mapa_b,self.revisar_b):w.setEnabled(m=='DUAS')
        h=self.foto.get('hipotese') or {}
        p=self.pagina
        posterior=any(p.registros[u]['rev']!=r.get('rev') for u,r in self.indice.origens.items() if u in p.registros)
        posterior|=any(p.registros[r['uuid']]['rev']!=r.get('rev') for r in self.foto.get('participantes',())
                       if r['uuid'] in p.registros)
        posterior|=any((r.get('contexto_veredito') or {}).get('execucao')==self.foto['uuid'] and
                       r.get('data_utc','')>self.foto.get('data_utc','') for r in p.registros.values())
        texto=f"{h.get('nome','Hipótese temporária')} · revisão {h.get('rev','—')[:8]} · execução {self.foto['uuid'][:8]}"
        if posterior or (p._hip_ativa or {}).get('rev')!=h.get('rev') or p._revisao().get('uuid')!=self.foto.get('modelo_rev'):
            texto+='\nFotografia anterior. As alterações posteriores ficam fora desta consulta.'
        self.contexto.setText(texto)
        p.central.mapa.limpar()
        resumo,grupos,origens=self.indice.consultar(m,self.a.currentData(),self.b.currentData())
        cores={'A':'alcance_a','B':'alcance_b','AMBAS':'alcance_comum','NENHUMA':'alcance_sem',
               'UMA':'alcance_a','MULTIPLAS':'alcance_comum'}
        p.central.mapa.destacar_investigacao([
            (cores[k],QgsGeometry.collectGeometry([g for _,g in items if not g.isEmpty()])) for k,items in grupos.items()
            if k!='NENHUMA' or m!='UMA'],self.crs)
        linhas=[]
        legenda={'A':'Azul','B':'Laranja','AMBAS':'Verde','NENHUMA':'Cinza','UMA':'Azul','MULTIPLAS':'Verde'}
        for k,r in resumo.items():linhas.append(f"{legenda[k]} · {LEGENDA[k]} · {r['pipes']} Pipes · {r['comprimento_m']:.2f} m")
        for u,r in origens.items():
            outras=', '.join(self.nome(outro) for outro in r['origens'] if outro!=u) or 'nenhuma'
            linhas.append(f"{self.nome(u)} · {r['pipes']} Pipes, {r['segmentos']} segmentos, {r['nos']} nós, "
                          f"{r['componentes']} componentes · {max(0.,self.indice.total_m-r['comprimento_m']):.2f} m fora do alcance. "
                          f"Origens que compartilham componentes: {outras}.")
        self.resumo.setText('\n'.join(linhas))

    def closeEvent(self,evento):
        if self.capturando:self.pagina.cancelar_captura(reabrir=False)
        self.pagina.central.mapa.limpar()
        super().closeEvent(evento)


class AlcanceOrigensUI:
    def consultar_alcance(self):
        if self.central.ocupado():return
        if not self.dados:
            self.status.setText('Abra uma execução salva para consultar o alcance das origens.')
            return
        dlg=getattr(self,'_consulta_alcance',None)
        if dlg is not None and not sip.isdeleted(dlg):
            if dlg.foto is self.dados:
                dlg.show();dlg.raise_();return
            dlg.close()
        foto=self.dados

        def abrir(indice):
            if self.dados is not foto or self._projeto()['uuid']!=foto['projeto_uid']:return
            self._indice_alcance=indice
            self._consulta_alcance=ConsultaAlcance(self,indice)
            self._consulta_alcance.show()

        indice=getattr(self,'_indice_alcance',None)
        if indice and indice.foto is foto:abrir(indice)
        else:self._tarefa_cartografica('Indexar alcance das origens da execução',
                lambda parar,_:AlcanceOrigens(foto,parar),lambda indice:QTimer.singleShot(0,lambda:abrir(indice)))
