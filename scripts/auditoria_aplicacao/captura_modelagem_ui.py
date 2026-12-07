"""Sessão cartográfica para escolher feições a partir de uma janela do Auditor."""

from qgis.PyQt import sip
from qgis.core import QgsGeometry, QgsRectangle

from .mapa_topologia_gis import IndiceSelecao, clique_metricas, escolher


def capturar(pagina, janela, elementos, crs, receber, *, rotulo, mensagem, muitos=False,
             retangulo=False, iniciar=None, concluir=None, cancelar=None):
    geometria_janela=janela.saveGeometry()

    def pronto(indice):
        if sip.isdeleted(janela):return
        if not indice.elementos:
            pagina.status.setText('Nenhuma geometria disponível para seleção.')
            return
        pontos=[]
        canvas=pagina.app.iface.mapCanvas()

        def voltar(acao):
            if sip.isdeleted(janela):return
            janela.restoreGeometry(geometria_janela)
            janela.show()
            janela.raise_()
            janela.activateWindow()
            if acao:acao()

        def clique(p,sair):
            g,tol=clique_metricas(canvas,p,crs)
            if retangulo:
                pontos.append(g.asPoint())
                if len(pontos)==1:
                    pagina._mensagem_captura('Primeiro canto escolhido. Clique no canto oposto.')
                    return
                zona=QgsGeometry.fromRect(QgsRectangle(*pontos))
                pontos.clear()
                alvos=indice.intersectar(zona)
            else:
                alvo=escolher(pagina,indice.consultar(g,tol),lambda r:rotulo(r[2]),canvas=canvas,crs=crs)
                alvos=[alvo[2]] if alvo else []
            if not alvos:
                pagina._mensagem_captura('Nenhuma feição escolhida. Tente outro local ou pressione Esc.')
                return
            receber(alvos,g)
            if not muitos:sair(True)
        if pagina.iniciar_ferramenta(clique,lambda:voltar(concluir),lambda:voltar(cancelar)):
            janela.hide()
            pagina._mensagem_captura(mensagem)
            if iniciar:iniciar()
    pagina._tarefa_cartografica('Indexando geometrias para seleção',lambda p,_:IndiceSelecao(elementos,p),pronto)


def selecionar_pipes(pagina,janela,pipes,receber,*,anteriores=()):
    """Retorna as chaves de todos os segmentos dos Pipes físicos escolhidos."""
    from .gestao_modelagem import nome
    from .validacao_modelbuilder_gis import linha
    selecionados=set(anteriores)
    por_original={}
    for p in pipes:por_original.setdefault(p['original'],[]).append(p)
    def destaque():
        itens=[('tubo',linha(p)) for u in selecionados for p in por_original.get(u,())]
        pagina.central.mapa.destacar_investigacao(itens,pagina.crs_foto)
    def clique(rs,_):
        selecionados.symmetric_difference_update({r['original'] for r in rs})
        destaque()
        pagina._mensagem_captura(f'{len(selecionados)} Pipes físicos escolhidos. Clique para adicionar ou retirar. '
                                 'Botão direito conclui. Esc cancela.')
    capturar(pagina,janela,pipes,pagina.crs_foto,clique,
             rotulo=lambda r:f"{nome(r)} · {r.get('camada','')} · {r['uid'][:10]}",
             mensagem='Clique nas tubulações. Botão direito conclui. Esc cancela.',muitos=True,
             iniciar=destaque,cancelar=pagina.central.mapa.limpar,
             concluir=lambda:receber({('PIPE',p['uid']) for u in selecionados for p in por_original.get(u,())}))
