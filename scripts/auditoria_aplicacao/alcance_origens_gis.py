"""Índice derivado exclusivamente da fotografia de conectividade."""

from collections import Counter, defaultdict

from qgis.core import QgsGeometry

from auditoria_fronteiras.modelos import verificar_cancelamento
from .investigacao_gis import geometria


LEGENDA = {'A': 'Origem A', 'B': 'Origem B', 'AMBAS': 'A e B', 'NENHUMA': 'Sem alcance das origens consultadas',
           'UMA': 'Uma origem', 'MULTIPLAS': 'Múltiplas origens'}


class AlcanceOrigens:
    def __init__(self,foto,cancelar=None):
        self.foto=foto
        self.validas=set(foto['origens_validas'])
        self.origens={r['uuid']:r for r in foto.get('participantes',()) if r['tipo']=='ORIGEM'}
        self.tubos={t['uid']:t for t in foto['tubos']}
        self.segmentos=Counter(a['tubo'] for a in foto['arestas'])
        self.componentes={}
        self.total_m=0.
        for c in foto['componentes']:
            verificar_cancelamento(cancelar)
            gs=[]
            for u in c['tubos']:
                verificar_cancelamento(cancelar)
                t=self.tubos[u]
                g=t.get('geom') or geometria(t.get('wkb'))
                if g is not None:gs.append(g)
            self.componentes[c['uid']]=(c,QgsGeometry.collectGeometry(gs))
            self.total_m+=c['comprimento_m']

    def motivos(self,uid):
        if uid in self.validas:return ''
        r=next((r for r in self.foto.get('diagnosticos',()) if r.get('origem')==uid or r.get('uid')==uid),{})
        if uid not in self.origens:
            return r.get('motivo') or 'Esta origem está fora da execução de referência ou ainda precisa de cadastro.'
        return r.get('motivo') or 'A origem da fotografia tem portas ausentes, inválidas ou incompatíveis.'

    def resumir(self,comp):
        tubos={u for c in comp for u in c['tubos']}
        return dict(pipes=len({self.tubos[u].get('feicao') or u for u in tubos}),
                    segmentos=sum(self.segmentos[u] for u in tubos),nos=len({u for c in comp for u in c['nos']}),
                    componentes=len(comp),comprimento_m=sum(c['comprimento_m'] for c in comp),
                    origens=sorted({u for c in comp for u in c['origens'] if u in self.validas}))

    def consultar(self,modo,a=None,b=None):
        if modo not in ('UMA','DUAS','TODAS'):raise ValueError('Escolha um modo de alcance.')
        us=(a,) if modo=='UMA' else (a,b) if modo=='DUAS' else ()
        if modo=='DUAS' and a==b:raise ValueError('Escolha duas origens distintas para comparar.')
        for u in us:
            if motivo:=self.motivos(u):raise ValueError(motivo)
        grupos=defaultdict(list)
        alcancadas=defaultdict(list)
        for c,g in self.componentes.values():
            os=self.validas.intersection(c['origens'])
            if modo=='TODAS':
                papel='MULTIPLAS' if len(os)>1 else 'UMA' if os else 'NENHUMA'
            else:
                papel='AMBAS' if a in os and b in os and modo=='DUAS' else 'A' if a in os else 'B' if b in os else 'NENHUMA'
            grupos[papel].append((c,g))
            for u in os.intersection(us):alcancadas[u].append(c)
        return {k:self.resumir([c for c,_ in dados]) for k,dados in grupos.items()},grupos,{
            u:self.resumir(alcancadas[u]) for u in us}
