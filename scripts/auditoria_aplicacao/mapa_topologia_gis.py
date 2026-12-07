"""Consulta cartográfica e camadas geridas das hipóteses GIS."""

from qgis.PyQt.QtCore import QPoint, Qt, QVariant
from qgis.PyQt.QtGui import QColor, QCursor
from qgis.PyQt.QtWidgets import (QApplication, QComboBox, QDialog, QDialogButtonBox,
                               QInputDialog, QLabel, QPushButton, QVBoxLayout)
from qgis.core import (
    QgsCategorizedSymbolRenderer, QgsCoordinateReferenceSystem, QgsCoordinateTransform,
    QgsFeature, QgsFeatureRequest, QgsField, QgsGeometry, QgsLineSymbol, QgsMarkerSymbol,
    QgsPointXY, QgsProject, QgsRectangle, QgsRendererCategory, QgsVectorLayer,
)
from qgis.gui import QgsMapToolEmitPoint, QgsRubberBand

from .grafo_gis import _indexar, ROTULOS
from .investigacao_gis import geometria
from . import intervencoes_gis as interv
from .procedencia_conexoes import nome_conexao,procedencia
from auditoria_fronteiras.modelos import verificar_cancelamento


GRUPO = 'WATER NETWORK AUDITOR — MODELO GIS'
PAPEL = 'wna/topologia_gis/papel'
CONTEXTO = 'wna/topologia_gis/projeto'

# Formas, preenchimento e contorno distinguem os estados também sem as cores.
ESTILOS = {
    'CADASTRADA':('Fonte cadastrada habilitada','triangle','#19a2cf','solid'),
    'INFORMADA':('Fonte complementar habilitada','pentagon','#118b76','solid'),
    'A_CONFIRMAR':('Fonte a confirmar habilitada','diamond','#d99523','solid'),
    'PROPOSTA':('Fonte proposta habilitada','triangle','#00000000','dash'),
    'HIPOTETICA':('Fonte hipotética habilitada','pentagon','#00000000','dash'),
    'DESABILITADA':('Fonte fora da hipótese','triangle','#879197','dot'),
    'CONFIRMADA':('Conexão confirmada nesta hipótese','circle','#119b73','solid'),
    'DECLARADA':('Conexão declarada nesta hipótese','square','#177ead','solid'),
    'CANDIDATA':('Conexão candidata','diamond','#e59c13','solid'),
    'SEPARADA':('Sem conexão','cross2','#7f878d','solid'),
    'HIPOTESE':('Conexão proposta ou hipotética','circle','#00000000','dash'),
    'FORA':('Conexão fora da hipótese','square','#00000000','dot'),
    'INDETERMINADA':('Conexão indeterminada','hexagon','#9868c4','solid'),
    'DIAGNOSTICO':('Diagnóstico','cross','#b8589a','solid'),
}


def _ponto(xy):
    return QgsGeometry.fromPointXY(QgsPointXY(*xy))


def _transformar(g, origem, destino, contexto=None):
    if not origem.isValid() or not destino.isValid():
        raise ValueError('Confira o CRS da geometria e do mapa.')
    if origem!=destino:
        trans=QgsCoordinateTransform(origem,destino,contexto if contexto is not None else QgsProject.instance())
        if g.transform(trans)!=0:
            raise ValueError('Não foi possível transformar a posição selecionada.')
    return g


def geometria_referencia(r, destino, contexto=None):
    g=geometria(r.get('wkb'))
    if g is None and r.get('xy'):
        g=_ponto(r['xy'])
    if g is None or not r.get('crs'):return None
    return _transformar(g,QgsCoordinateReferenceSystem(r['crs']),destino,contexto)


def pontos_portas(portas,tubos):
    pontos=[]
    for u,pos in portas:
        t=tubos.get(u,{})
        g=t.get('geom') or geometria(t.get('wkb'))
        if g is not None and not g.isEmpty() and g.length()>0:
            p=g.interpolate(g.length()*pos).asPoint()
            pontos.append([p.x(),p.y()])
    return pontos


def estilo_conexao(r, ativo):
    if not ativo:return 'FORA'
    decisao=r.get('decisao','CANDIDATA')
    if decisao=='CONFIRMADA':
        if r['situacao'] in ('HIPOTETICA','PROPOSTA'):return 'HIPOTESE'
        return 'CONFIRMADA' if r.get('candidato') else 'DECLARADA'
    return decisao


class IndiceSelecao:
    def __init__(self, elementos, cancelar=None):
        self.elementos=[]
        self.geometrias=[]
        for e in elementos:
            verificar_cancelamento(cancelar)
            wkb=e.get('wkb')
            g=e.get('geom') or geometria(wkb.hex() if isinstance(wkb,bytes) else wkb)
            if g is not None and not g.isEmpty():
                self.elementos.append(e)
                self.geometrias.append(g)
        self.indice=_indexar(self.geometrias)
        verificar_cancelamento(cancelar)

    def consultar(self,g,distancia):
        caixa=QgsRectangle(g.boundingBox())
        caixa.grow(distancia)
        encontrados=[]
        for i in self.indice.intersects(caixa):
            outra=self.geometrias[i]
            d=outra.distance(g)
            if 0<=d<=distancia:
                encontrados.append((d,self.elementos[i]['uid'],self.elementos[i],outra))
        return sorted(encontrados,key=lambda r:r[:2])

    def intersectar(self,g):
        return [self.elementos[i] for i in self.indice.intersects(g.boundingBox())
                if self.geometrias[i].intersects(g)]


def clique_metricas(canvas,ponto,crs,pixels=8):
    origem=canvas.mapSettings().destinationCrs()
    g=_transformar(QgsGeometry.fromPointXY(ponto),origem,crs)
    raio=pixels*canvas.mapUnitsPerPixel()
    x,y=ponto.x(),ponto.y()
    limites=(_transformar(_ponto(xy),origem,crs) for xy in ((x+raio,y),(x,y+raio)))
    return g,max(g.distance(limite) for limite in limites)

def escolher(parent, itens, rotulo, *, canvas=None, crs=None):
    if not itens:return None
    if len(itens)==1:return itens[0]
    nomes=[f'{rotulo(r)} · opção {i+1}' for i,r in enumerate(itens)]
    if canvas is not None and crs is not None:
        return EscolhaCartografica(parent,canvas,crs,itens,nomes).escolher()
    nome,ok=QInputDialog.getItem(parent,'Escolher feição no mapa','Foram encontradas várias feições',nomes,editable=False)
    return itens[nomes.index(nome)] if ok else None


class EscolhaCartografica(QDialog):
    def __init__(self,parent,canvas,crs,itens,nomes):
        super().__init__(parent,Qt.Tool)
        self.setWindowTitle('Escolher feição no mapa')
        self.canvas,self.crs,self.itens=canvas,crs,itens
        self.faixa=QgsRubberBand(canvas,itens[0][3].type())
        self.faixa.setColor(QColor('#fef153'))
        self.faixa.setSecondaryStrokeColor(QColor('#172234'))
        self.faixa.setWidth(5)
        self.faixa.setZValue(10000)
        layout=QVBoxLayout(self)
        self.combo=QComboBox()
        self.combo.addItems(nomes)
        self.combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.combo.setMinimumContentsLength(32)
        for i,nome in enumerate(nomes):self.combo.setItemData(i,nome,Qt.ToolTipRole)
        layout.addWidget(self.combo)
        self.detalhe=QLabel()
        self.detalhe.setWordWrap(True)
        layout.addWidget(self.detalhe)
        botoes=QDialogButtonBox()
        localizar=QPushButton('Localizar no mapa')
        localizar.clicked.connect(self.localizar)
        botoes.addButton(localizar,QDialogButtonBox.ActionRole)
        botoes.addButton('Escolher',QDialogButtonBox.AcceptRole)
        botoes.addButton(QDialogButtonBox.Cancel)
        botoes.accepted.connect(self.accept)
        botoes.rejected.connect(self.reject)
        layout.addWidget(botoes)
        self.combo.currentIndexChanged.connect(self.mostrar)
        self.combo.highlighted.connect(self.mostrar)
        self.vista=self.combo.view()
        self.vista.installEventFilter(self)
        self.mostrar(0)

    def eventFilter(self,obj,event):
        from qgis.PyQt.QtCore import QEvent
        if obj is self.vista and event.type()==QEvent.Hide:
            self.mostrar(self.combo.currentIndex())
        return super().eventFilter(obj,event)

    def mostrar(self,i):
        d,_,r,g=self.itens[i]
        self.faixa.reset(g.type())
        geom=_transformar(QgsGeometry(g),self.crs,self.canvas.mapSettings().destinationCrs())
        self.faixa.setToGeometry(geom,None)
        detalhes=[f'{d:.3f} m do clique']
        for k,nome in (('camada','Camada'),('gis_id','ID GIS'),('label','Label'),('diametro_mm','Diâmetro (mm)'),
                       ('material','Material'),('classificacao','Classificação'),('atividade','Atividade')):
            valor=r.get(k,r.get('id') if k=='gis_id' else r.get('funcao') if k=='classificacao' else None)
            if valor is not None and valor!='':detalhes.append(f'{nome}: {valor}')
        self.detalhe.setText(' · '.join(map(str,detalhes)))

    def localizar(self):
        g=_transformar(QgsGeometry(self.itens[self.combo.currentIndex()][3]),self.crs,
                      self.canvas.mapSettings().destinationCrs())
        self.canvas.setCenter(g.boundingBox().center())
        self.canvas.refresh()

    def escolher(self):
        self.adjustSize()
        p=QCursor.pos()
        tela=QApplication.screenAt(p) or self.canvas.screen()
        a=tela.availableGeometry()
        x=p.x()+60 if p.x()<a.center().x() else p.x()-self.width()-60
        self.move(QPoint(max(a.left(),min(x,a.right()-self.width())),
                         max(a.top(),min(p.y()+32,a.bottom()-self.height()))))
        try:return self.itens[self.combo.currentIndex()] if self.exec_()==QDialog.Accepted else None
        finally:
            self.faixa.hide()
            self.canvas.scene().removeItem(self.faixa)
            self.deleteLater()


def fracao_clicada(linha,ponto,tolerancia):
    medida=linha.lineLocatePoint(ponto)
    comprimento=linha.length()
    if medida<0 or comprimento<=0:raise ValueError('A linha não permite projetar a posição.')
    if comprimento>2*tolerancia:
        if medida<=tolerancia:return 0.
        if comprimento-medida<=tolerancia:return 1.
    return round(max(0.,min(1.,medida/comprimento)),12)


class FerramentaMapa(QgsMapToolEmitPoint):
    """Captura explícita. Esc cancela e botão direito conclui."""
    def __init__(self,canvas,clique,concluir,cancelar):
        super().__init__(canvas)
        self._cancelar=cancelar
        self.canvasClicked.connect(lambda p,b: clique(p) if b==Qt.LeftButton else concluir() if b==Qt.RightButton else None)
        self.setCursor(Qt.CrossCursor)

    def keyPressEvent(self,evento):
        if evento.key()==Qt.Key_Escape:
            evento.accept()
            self._cancelar()
        else:super().keyPressEvent(evento)


class MapaTopologiaGIS:
    NOMES={'origens':'Fontes de água','conexoes':'Conexões e interpretações',
           'vinculos':'Vínculos topológicos (linhas auxiliares)',
           'componentes':'Componentes','diagnosticos':'Diagnósticos'}

    def __init__(self):
        self.registros={}
        self.projeto=None
        self.camadas={}

    def _grupo(self):
        raiz=QgsProject.instance().layerTreeRoot()
        grupos=[g for g in raiz.findGroups() if g.customProperty(CONTEXTO)==self.projeto]
        if grupos:return grupos[0]
        g=raiz.insertGroup(0,GRUPO)
        g.setCustomProperty(CONTEXTO,self.projeto)
        return g

    def _camada(self,papel,crs):
        p=QgsProject.instance()
        anterior=next((c for c in p.mapLayers().values()
                       if c.customProperty(CONTEXTO)==self.projeto and c.customProperty(PAPEL)==papel),None)
        if anterior is not None and anterior.crs()==crs:
            return anterior,False
        vis=True
        if anterior is not None:
            no=p.layerTreeRoot().findLayer(anterior.id())
            vis=no.itemVisibilityChecked() if no else True
            p.removeMapLayer(anterior.id())
        tipo='LineString' if papel in ('vinculos','propostas') else 'Point'
        c=QgsVectorLayer(tipo,self.NOMES.get(papel,'Tubulações propostas'),'memory')
        c.setCrs(crs)
        c.setCustomProperty(CONTEXTO,self.projeto)
        c.setCustomProperty(PAPEL,papel)
        c.setCustomProperty('skipMemoryLayersCheck',1)
        c.dataProvider().addAttributes([QgsField(k,QVariant.String) for k in ('UID','Nome','Estado','Contexto')])
        c.updateFields()
        c.setReadOnly(True)
        p.addMapLayer(c,False)
        self._grupo().addLayer(c).setItemVisibilityChecked(vis if papel not in ('diagnosticos','componentes') else False)
        return c,True

    def _estilo(self,c,papel):
        if papel=='vinculos':
            c.renderer().setSymbol(QgsLineSymbol.createSimple(dict(line_color='#508caa',line_style='dash',line_width='0.45')))
            return
        if papel=='propostas':
            categorias=[]
            for estado,cor,rotulo in [('INCLUIDA','#b6631d','Proposta incluída'),('FORA','#838b96','Proposta fora da hipótese')]:
                simbolo=QgsLineSymbol.createSimple(dict(line_color=cor,line_style='dash',line_width='0.65'))
                categorias.append(QgsRendererCategory(estado,simbolo,rotulo))
            c.setRenderer(QgsCategorizedSymbolRenderer('Estado',categorias))
            return
        categorias=[]
        chaves={
            'origens':('CADASTRADA','INFORMADA','A_CONFIRMAR','PROPOSTA','HIPOTETICA','DESABILITADA'),
            'conexoes':('CONFIRMADA','DECLARADA','CANDIDATA','SEPARADA','HIPOTESE','FORA','INDETERMINADA'),
        }.get(papel,('DIAGNOSTICO',))
        for chave in chaves:
            rotulo,forma,cor,contorno=ESTILOS[chave]
            borda='#d69025' if chave=='HIPOTESE' else '#258a99' if chave in ('HIPOTETICA','PROPOSTA') else '#263b42'
            if cor=='#00000000':cor='0,0,0,0'
            s=QgsMarkerSymbol.createSimple(dict(name=forma,color=cor,outline_color=borda,outline_style=contorno,
                                                outline_width='0.45',size='3.9' if papel=='origens' else '2.8'))
            categorias.append(QgsRendererCategory(chave,s,rotulo if papel!='componentes' else 'Componente'))
        c.setRenderer(QgsCategorizedSymbolRenderer('Estado',categorias))

    def atualizar(self,projeto,crs,registros,ativos,resultado=None,contexto=''):
        if not crs.isValid():return
        self.projeto=projeto
        for g in QgsProject.instance().layerTreeRoot().findGroups():
            outro=g.customProperty(CONTEXTO)
            if outro and outro!=projeto and g.itemVisibilityChecked():
                g.setCustomProperty('wna/topologia_gis/ocultado_por_contexto',1)
                g.setItemVisibilityChecked(False)
            if outro==projeto and g.customProperty('wna/topologia_gis/ocultado_por_contexto'):
                g.removeCustomProperty('wna/topologia_gis/ocultado_por_contexto')
                g.setItemVisibilityChecked(True)
        campos={k:[] for k in self.NOMES}
        self.registros={}
        candidatas={x['uid']:x for x in (resultado or {}).get('diagnosticos',[])
                    if x['tipo'] in ('CONEXAO_T','EXTREMIDADES_PROXIMAS','CRUZAMENTO')}
        representadas=set()
        foto=resultado or {}
        aplicados={r['uuid']:r.get('rev') for r in foto.get('participantes',())}

        def adicionar(papel,uid,nome,estado,g,registro):
            if g is None or g.isEmpty():return
            campos[papel].append((uid,nome,estado,g,registro))
            self.registros[(papel,uid)]=registro

        for r in registros:
            u=r['uuid']
            ativo=u in ativos
            nome=nome_conexao(r,r.get('categoria') or u[:8])
            try:
                g=geometria_referencia(r,crs)
                crs_r=QgsCoordinateReferenceSystem(r.get('crs_rede') or r.get('crs') or '')
                pontos=[_transformar(_ponto(xy),crs_r,crs) for xy in r.get('pontos_rede',[])]
            except (ValueError,RuntimeError):
                continue
            if r['tipo']=='ORIGEM':
                adicionar('origens',u,nome,r['situacao'] if ativo else 'DESABILITADA',g,r)
                if g is not None and g.type()==0 and not g.isMultipart():
                    for ponto in pontos if ativo else ():
                        if g.distance(ponto)>1e-8:
                            link=QgsGeometry.fromPolylineXY([QgsPointXY(g.asPoint()),QgsPointXY(ponto.asPoint())])
                            adicionar('vinculos',u,nome,'VINCULO',link,r)
                            adicionar('conexoes',u,nome,'DECLARADA',ponto,r)
            elif r['tipo']=='CONEXAO':
                cand=candidatas.get(r.get('candidato'))
                if g is None and cand and resultado:
                    g=geometria(cand.get('wkb'))
                if ativo and cand:representadas.add(cand['uid'])
                gs=[g] if g is not None else pontos
                for ponto in gs:
                    adicionar('conexoes',u,nome,estilo_conexao(r,ativo),ponto,r)
                if ativo and len(pontos)==2 and pontos[0].distance(pontos[1])>1e-8:
                    adicionar('vinculos',u,nome,'VINCULO',QgsGeometry.fromPolylineXY(
                        [QgsPointXY(p.asPoint()) for p in pontos]),r)
            elif r['tipo']=='PIPE':
                campos.setdefault('propostas',[])
                adicionar('propostas',u,nome,'INCLUIDA' if ativo else 'FORA',g,r)
        for u,c in candidatas.items():
            if u not in representadas:
                adicionar('conexoes',u,ROTULOS[c['tipo']],'CANDIDATA',geometria(c['wkb']),c)
        for r in (resultado or {}).get('diagnosticos',[]):
            g=geometria(r.get('wkb'))
            if r['uid'] not in candidatas and g is not None:
                adicionar('diagnosticos',r['uid'],ROTULOS[r['tipo']],'DIAGNOSTICO',g.centroid(),r)
        for c in (resultado or {}).get('componentes',[]):
            if c.get('extensao'):
                caixa=c['extensao']
                adicionar('componentes',c['uid'],'Componente '+c['uid'][:8],'DIAGNOSTICO',
                          _ponto([(caixa[0]+caixa[2])/2,(caixa[1]+caixa[3])/2]),c)
        if 'propostas' in self.camadas:campos.setdefault('propostas',[])
        for papel,feicoes in campos.items():
            c,nova=self._camada(papel,crs)
            if nova:self._estilo(c,papel)
            provedor=c.dataProvider()
            novas=[QgsField(k,QVariant.Int if k=='WNA_MODIF' else QVariant.String) for k in interv.CAMPOS
                   if c.fields().indexOf(k)<0]
            if novas:
                provedor.addAttributes(novas)
                c.updateFields()
            provedor.truncate()
            fs=[]
            for u,nome,estado,g,r in feicoes:
                f=QgsFeature(c.fields())
                f.setGeometry(g)
                trace=None
                if r.get('tipo')=='CONEXAO':
                    aplicado=r.get('rev') and aplicados.get(u)==r['rev']
                    res=foto.get('resolucoes_conexoes',{}).get(u) if aplicado else None
                    trace=next(interv._relacao(foto,r,None,res))
                elif r.get('tipo')=='PIPE':
                    aplicado=u in foto.get('propostas_aplicadas',()) and aplicados.get(u)==r.get('rev')
                    trace=interv.registro(foto,r,'PIPE_COMPLEMENTAR',[u],procedencia(r),'APLICADA' if aplicado else 'PENDENTE',chave=u)
                elif u in candidatas:
                    trace=interv.registro(foto,r,'CANDIDATA',[u,*r.get('tubos',())],'INFERENCIA','SUGERIDA')
                f.setAttributes([u,nome,estado,contexto,*interv.campos(trace).values()])
                fs.append(f)
            provedor.addFeatures(fs)
            c.updateExtents()
            c.triggerRepaint()
            self.camadas[papel]=c.id()

    def consultar(self,g,crs,tolerancia):
        p=QgsProject.instance()
        achados={}
        for papel,id_camada in self.camadas.items():
            camada=p.mapLayer(id_camada)
            no=p.layerTreeRoot().findLayer(id_camada)
            if camada is None or no is None or not no.isVisible():continue
            pt=_transformar(QgsGeometry(g),crs,camada.crs())
            caixa=QgsRectangle(pt.boundingBox())
            caixa.grow(tolerancia)
            estados=None
            if isinstance(camada.renderer(),QgsCategorizedSymbolRenderer):
                estados={str(c.value()) for c in camada.renderer().categories() if c.renderState()}
            for f in camada.getFeatures(QgsFeatureRequest().setFilterRect(caixa)):
                if estados is not None and f['Estado'] not in estados:continue
                if (papel,f['UID']) in self.registros and f.geometry().distance(pt)<=tolerancia:
                    achados.setdefault(f['UID'],(f['Nome'],self.registros[(papel,f['UID'])]))
        return list(achados.values())
