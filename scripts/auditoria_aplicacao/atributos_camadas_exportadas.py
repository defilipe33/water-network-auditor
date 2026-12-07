"""Acrescenta campos de origem sem sobrescrever controles do Auditor."""

from collections import defaultdict
from datetime import date, datetime
import json
import re
import unicodedata

from qgis.PyQt.QtCore import QVariant

from auditoria_fronteiras.entradas import digest
from auditoria_fronteiras.modelos import verificar_cancelamento


TIPOS_QT = {int(QVariant.Bool):'BOOLEANO',int(QVariant.Int):'INTEIRO',
            int(QVariant.UInt):'INTEIRO64',int(QVariant.LongLong):'INTEIRO64',int(QVariant.ULongLong):'INTEIRO64',
            int(QVariant.Double):'REAL',int(QVariant.String):'TEXTO',int(QVariant.Date):'DATA',
            int(QVariant.DateTime):'DATA_HORA',int(QVariant.Time):'HORA',int(QVariant.ByteArray):'BINARIO',
            int(QVariant.List):'JSON',int(QVariant.StringList):'JSON',int(QVariant.Map):'JSON'}
COLUNAS_REFERENCIA=('camada','uid_exportado','uid_cadastro','origem','camada_origem','fontes')


def _tipo(valor):
    if valor is None:return None
    if isinstance(valor,bool):return 'BOOLEANO'
    if isinstance(valor,int):return 'INTEIRO64'
    if isinstance(valor,float):return 'REAL'
    if isinstance(valor,str):return 'TEXTO'
    if isinstance(valor,dict) and valor.get('codificacao')=='hex' and isinstance(valor.get('bytes'),str):
        return 'BINARIO'
    return 'JSON'


def _nome_campo(nome,usados,shp,chave,qualificar):
    if shp:
        nome=''.join(c for c in unicodedata.normalize('NFKD',nome) if not unicodedata.combining(c))
        nome=re.sub(r'[^A-Za-z0-9_]','_',nome)
        if not nome or not nome[0].isalpha():nome='gis_'+nome
        nome=nome[:10]
    elif not nome or '\0' in nome:
        nome='campo_gis'
    if qualificar or nome.casefold() in usados:
        sufixo=digest(chave)
        nome=(nome[:4]+'_'+sufixo[:5]) if shp else 'gis_'+nome+'_'+sufixo[:8]
    tentativa=nome
    i=0
    while tentativa.casefold() in usados:
        i+=1
        prefixo=(str(i)+'_') if shp else '_'+str(i)
        tentativa=(nome[:10-len(prefixo)]+prefixo) if shp else nome+prefixo
    usados.add(tentativa.casefold())
    return tentativa


class CamposExportados:
    def __init__(self,nome,linhas,localizador,controles,formato,fontes,cancelar):
        self.nome=nome
        self.shp=formato=='ESRI Shapefile'
        self.campos={}
        self.valores=[]
        self.referencias=[]
        por_nome=defaultdict(set)
        for r in linhas:
            verificar_cancelamento(cancelar)
            dados={}
            uid=r.get('WNA_UID') or r['uid']
            for c in localizador(r):
                us=c.get('fontes') or []
                origem=c.get('origem') or (us[0] if us else c.get('camada') or 'LEGADO')
                esquema={}
                for fonte in reversed(us):
                    esquema.update(fontes.get(fonte,{}).get('campos_originais',{}))
                valores=c.get('atributos_originais') or {}
                self.referencias.append(dict(camada=nome,uid_exportado=uid,uid_cadastro=c['uid'],
                                             origem=origem,camada_origem=c.get('camada'),fontes=us))
                for campo in esquema.keys()|valores.keys():
                    chave=(origem,campo)
                    por_nome[campo.casefold()].add(origem)
                    fisico=self.campos.setdefault(chave,dict(origem=origem,origem_campo=campo,camada_origem=c.get('camada'),
                        fontes=set(),tipo_provedor=esquema.get(campo,{}),tipos=set(),coluna=None,ocorrencias_auxiliares=0))
                    fisico['fontes'].update(us)
                    if not fisico['tipo_provedor'] and campo in esquema:fisico['tipo_provedor']=esquema[campo]
                    valor=valores.get(campo)
                    if (t:=_tipo(valor)):fisico['tipos'].add(t)
                    if chave in dados and dados[chave]!=valor:
                        dados[chave]=None
                        fisico['ocorrencias_auxiliares']+=1
                    else:dados[chave]=valor
            self.valores.append(dados)
        usados={n.casefold() for n in controles}|{'fid','geom','ogc_fid'}
        maximo=255 if self.shp else 1950
        for chave,f in sorted(self.campos.items()):
            f['fontes']=sorted(f['fontes'])
            inf=f.pop('tipos')
            f['tipo']=TIPOS_QT.get(f['tipo_provedor'].get('tipo')) or (next(iter(inf)) if len(inf)==1 else
                       'REAL' if inf and inf<={'INTEIRO64','REAL'} else 'JSON' if inf else 'TEXTO')
            possivel=not self.shp or f['tipo'] not in ('DATA_HORA','HORA','BINARIO','JSON')
            if possivel and len(usados)<maximo:
                campo=f['origem_campo']
                f['coluna']=_nome_campo(campo,usados,self.shp,chave,len(por_nome[campo.casefold()])>1)
            f['armazenamento']='CAMADA_E_INVENTARIO' if f['coluna'] else 'INVENTARIO_AUXILIAR'

    def criar_campos(self,camada):
        from osgeo import ogr
        tipos={'BOOLEANO':ogr.OFTInteger,'INTEIRO':ogr.OFTInteger,'INTEIRO64':ogr.OFTInteger64,'REAL':ogr.OFTReal,
               'DATA':ogr.OFTDate,'DATA_HORA':ogr.OFTDateTime,'BINARIO':ogr.OFTBinary}
        for spec in self.campos.values():
            coluna=spec['coluna']
            if coluna is None:continue
            tipo=spec['tipo']
            campo=ogr.FieldDefn(coluna,tipos.get(tipo,ogr.OFTString))
            if not self.shp and tipo=='BOOLEANO':campo.SetSubType(ogr.OFSTBoolean)
            if self.shp and tipo in ('TEXTO','HORA'):campo.SetWidth(254)
            if camada.CreateField(campo)!=0:raise OSError('Falha ao criar o atributo GIS '+coluna)

    def preencher(self,feicao,i):
        for chave,valor in self.valores[i].items():
            if valor is None:continue
            spec=self.campos[chave]
            coluna,tipo=spec['coluna'],spec['tipo']
            if coluna is None:continue
            try:
                if tipo=='BINARIO':
                    feicao.SetFieldBinaryFromHexString(coluna,valor['bytes'])
                elif tipo in ('DATA','DATA_HORA'):
                    if tipo=='DATA':
                        d=date.fromisoformat(valor)
                        feicao.SetField(coluna,d.year,d.month,d.day,0,0,0,0)
                    else:
                        d=datetime.fromisoformat(valor)
                        offset=d.utcoffset()
                        minutos=int(offset.total_seconds()/60) if offset is not None else 0
                        tz=100+minutos//15 if offset is not None and minutos%15==0 else 0
                        if offset is not None and not tz:spec['ocorrencias_auxiliares']+=1
                        feicao.SetField(coluna,d.year,d.month,d.day,d.hour,d.minute,d.second+d.microsecond/1e6,tz)
                elif tipo in ('BOOLEANO','INTEIRO','INTEIRO64'):
                    if not isinstance(valor,int) or not -(1<<63)<=valor<(1<<63):
                        raise ValueError('Inteiro fora da faixa do formato')
                    feicao.SetField(coluna,int(valor))
                elif tipo=='REAL':
                    feicao.SetField(coluna,float(valor))
                else:
                    texto=json.dumps(valor,ensure_ascii=False) if tipo=='JSON' else str(valor)
                    if self.shp and ('\0' in texto or len(texto.encode('utf8'))>254):
                        raise ValueError('Texto armazenado integralmente no inventário auxiliar')
                    feicao.SetField(coluna,texto)
            except (ValueError,TypeError,KeyError,OverflowError,RuntimeError):
                spec['ocorrencias_auxiliares']+=1

    def dicionario(self):
        return [dict(spec,camada=self.nome) for spec in self.campos.values()]
