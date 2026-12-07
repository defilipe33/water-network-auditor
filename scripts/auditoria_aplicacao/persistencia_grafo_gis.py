"""GeoPackages próprios com resultados imutáveis e revisões anexadas."""

from contextlib import closing
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
from uuid import uuid4

from auditoria_fronteiras.versoes import abrir_ro
from auditoria_fronteiras.modelos import verificar_cancelamento

from .analise_modelo_gis import publicar


SITUACOES = {
    'CADASTRADA':'Origem cadastrada', 'INFORMADA':'Existente informado',
    'A_CONFIRMAR':'Existente a confirmar', 'PROPOSTA':'Proposto', 'HIPOTETICA':'Hipotético',
}
DECISOES = {'CONFIRMADA':'Conexão confirmada', 'SEPARADA':'Sem conexão',
            'CANDIDATA':'Conexão candidata', 'INDETERMINADA':'Indeterminado'}


def complemento_editavel(r):
    return r['tipo'] in ('CONEXAO','PIPE') or (
        r['tipo'] == 'ORIGEM' and r.get('situacao') != 'CADASTRADA' and not r.get('equipamento'))


def alterar_exclusao(caminho, projeto_uid, registro, excluido):
    """Anexa uma revisão ao complemento e mantém o UUID e as fotos anteriores."""
    if not complemento_editavel(registro):
        raise ValueError('A origem cadastrada no GIS só pode ser retirada da hipótese.')
    if excluido == bool(registro.get('excluido')):
        raise ValueError('O complemento já está nesta situação.')
    dados=dict(registro,excluido=excluido)
    if excluido:
        dados['habilitado_antes_excluir']=registro.get('habilitado',True)
        dados['habilitado']=False
    else:
        dados['habilitado']=dados.pop('habilitado_antes_excluir',True)
    return salvar_revisao(caminho, projeto_uid, registro['tipo'], dados,
                          registro['uuid'], registro['rev'])


def _json(dados):
    return json.dumps(dados,ensure_ascii=False,allow_nan=False,default=str,separators=(',',':'))


def _agora():
    return datetime.now(timezone.utc).isoformat()


def _criar_gpkg(caminho):
    from osgeo import ogr
    driver=ogr.GetDriverByName('GPKG')
    ds=driver.CreateDataSource(str(caminho))
    if ds is None:
        raise OSError('Não foi possível criar o GeoPackage de topologia GIS.')
    try:
        if ds.CreateLayer('TG_CONTEXTO',geom_type=ogr.wkbNone) is None:
            raise OSError('Não foi possível inicializar o GeoPackage de topologia GIS.')
    finally:
        ds=None


def _registrar(con,nome):
    con.execute("INSERT INTO gpkg_contents(table_name,data_type,identifier) VALUES(?,'attributes',?)",(nome,nome))


def _verificar(con):
    if con.execute('PRAGMA quick_check').fetchone()[0]!='ok':
        raise ValueError('Integridade da base topológica não confirmada.')


def criar_complementos(caminho, projeto_uid):
    caminho=Path(caminho)
    temporario=caminho.with_name('.preparando_'+uuid4().hex+'.gpkg')
    try:
        _criar_gpkg(temporario)
        with closing(sqlite3.connect(temporario)) as con, con:
            con.execute('CREATE TABLE TG_PROJETO(projeto_uid TEXT PRIMARY KEY, schema INTEGER NOT NULL)')
            con.execute('INSERT INTO TG_PROJETO VALUES(?,1)',(projeto_uid,))
            con.execute('''CREATE TABLE TG_REVISOES(
                rev TEXT PRIMARY KEY, uuid TEXT NOT NULL, tipo TEXT NOT NULL, anterior TEXT REFERENCES TG_REVISOES(rev),
                data_utc TEXT NOT NULL, dados TEXT NOT NULL)''')
            con.execute('CREATE INDEX tg_revisao_uuid ON TG_REVISOES(uuid)')
            for acao in ('UPDATE','DELETE'):
                con.execute(f"CREATE TRIGGER tg_imutavel_{acao} BEFORE {acao} ON TG_REVISOES "
                            "BEGIN SELECT RAISE(ABORT,'Acrescente uma revisão para alterar o histórico'); END")
            _registrar(con,'TG_PROJETO');_registrar(con,'TG_REVISOES');_verificar(con)
        publicar(temporario,caminho)
    finally:
        temporario.unlink(missing_ok=True)


def _identidade(con, projeto_uid):
    if con.execute('SELECT projeto_uid,schema FROM TG_PROJETO').fetchone()!=(projeto_uid,1):
        raise ValueError('Identidade ou versão do cadastro complementar incompatível.')


def identidade(caminho, projeto_uid):
    with abrir_ro(caminho) as con:
        _identidade(con,projeto_uid)
        _verificar(con)


def revisoes(caminho, projeto_uid, uid=None, *, tipo=None):
    if caminho is None:
        return []
    with abrir_ro(caminho) as con:
        _identidade(con,projeto_uid)
        termos, valores = [], []
        for campo, valor in (('uuid',uid),('tipo',tipo)):
            if valor is not None:
                termos.append(campo+'=?')
                valores.append(valor)
        cond=' WHERE '+' AND '.join(termos) if termos else ''
        linhas=con.execute('SELECT rev,uuid,tipo,anterior,data_utc,dados FROM TG_REVISOES'+cond+
                           ' ORDER BY rowid',valores)
        return [dict(json.loads(dados),rev=rev,uuid=u,tipo=tipo,anterior=ant,data_utc=data)
                for rev,u,tipo,ant,data,dados in linhas]


def vigentes(caminho, projeto_uid):
    return {r['uuid']:r for r in revisoes(caminho,projeto_uid)}


def salvar_revisao(caminho, projeto_uid, tipo, dados, uid=None, esperada=None, *, referencia=None):
    from .sugestoes_equipamentos import TIPO as SUGESTOES
    if tipo not in ('ORIGEM','CONEXAO','PIPE','HIPOTESE','DECISAO','DESTINO_ZONA','CORREDOR_NOME','CONJUNTO_WG',
                    'MODELBUILDER_PERFIL','MODELBUILDER_EXPORTACAO','MODELBUILDER_CORRECAO','MODELBUILDER_DESTINO',
                    'MODELBUILDER_VALIDACAO_CORRECAO','MODELBUILDER_USO_PIPES','MODELBUILDER_ASSOC_EQUIP',SUGESTOES):
        raise ValueError('Tipo de revisão inválido.')
    dados={k:v for k,v in dados.items() if k not in ('uuid','rev','tipo','anterior','data_utc')}
    if tipo in ('ORIGEM','CONEXAO','PIPE') and dados.get('situacao') not in SITUACOES:
        raise ValueError('Informe a natureza do complemento.')
    if tipo=='PIPE':
        from .tubulacoes_propostas import validar
        linha=validar(dados)
        dados.update(wkb=bytes(linha.asWkb()).hex(),comprimento_m=linha.length())
    if tipo=='CONEXAO' and dados.get('decisao') not in DECISOES:
        raise ValueError('Defina a interpretação da conexão.')
    if tipo=='HIPOTESE' and not str(dados.get('nome','')).strip():
        raise ValueError('Dê um nome à hipótese.')
    if tipo=='DESTINO_ZONA' and (not dados.get('topologia_uid') or not dados.get('zona')
                               or not isinstance(dados.get('destinos'),list)):
        raise ValueError('Informe a execução, a zona e os destinos declarados.')
    if tipo=='CORREDOR_NOME' and (not uid or not dados.get('analise_uid') or not str(dados.get('nome','')).strip()):
        raise ValueError('Informe a investigação, a identidade e o nome do corredor.')
    if tipo=='CONJUNTO_WG':
        from .conjuntos_modelagem import validar
        validar(dados,projeto_uid)
    if tipo=='MODELBUILDER_PERFIL':
        from .modelbuilder_gis import validar_perfil
        validar_perfil(dados)
    if tipo in ('MODELBUILDER_USO_PIPES','MODELBUILDER_ASSOC_EQUIP'):
        from .gestao_modelagem import validar
        validar(dados,projeto_uid,tipo)
    if tipo==SUGESTOES:
        from .sugestoes_equipamentos import validar_revisao
        validar_revisao(dados,projeto_uid)
    if tipo=='MODELBUILDER_CORRECAO':
        from .correcao_modelbuilder import validar
        validar(dados,projeto_uid)
    if tipo=='MODELBUILDER_VALIDACAO_CORRECAO':
        from .correcao_modelbuilder import validar_observacao
        validar_observacao(dados,projeto_uid)
    if tipo=='MODELBUILDER_DESTINO' and (dados.get('projeto_uid')!=projeto_uid or not dados.get('pasta')):
        raise ValueError('Informe a pasta escolhida para este projeto.')
    if tipo=='MODELBUILDER_EXPORTACAO' and (dados.get('projeto_uid')!=projeto_uid or not dados.get('topologia_uid')
                                           or not dados.get('pasta') or not dados.get('assinatura')):
        raise ValueError('Informe a execução, o pacote e sua assinatura.')
    if dados.get('excluido') and not complemento_editavel(dict(dados,tipo=tipo)):
        raise ValueError('Somente elementos complementares podem ser excluídos.')
    uid, rev=uid or uuid4().hex,uuid4().hex
    with closing(sqlite3.connect(caminho)) as con, con:
        con.execute('PRAGMA foreign_keys=ON')
        con.execute('BEGIN IMMEDIATE')
        _identidade(con,projeto_uid)
        if referencia:
            outra_uid,outra_rev=referencia
            rref=con.execute('SELECT rev FROM TG_REVISOES WHERE uuid=? ORDER BY rowid DESC LIMIT 1',
                             (outra_uid,)).fetchone()
            if rref!=(outra_rev,):
                raise ValueError('A revisão da relação principal mudou. Repita a auditoria.')
        r=con.execute('SELECT rev,tipo,dados FROM TG_REVISOES WHERE uuid=? ORDER BY rowid DESC LIMIT 1',(uid,)).fetchone()
        if (r[0] if r else None)!=esperada or r and r[1]!=tipo:
            raise ValueError('Revisão alterada por outra sessão. Reabra antes de salvar.')
        if tipo in ('CONEXAO','PIPE'):
            from .procedencia_conexoes import procedencia
            origem=json.loads(r[2]) if r else dados
            dados['procedencia_relacao']=procedencia(dict(origem,tipo=tipo))
        if r and tipo=='MODELBUILDER_CORRECAO' and dados.get('estado')=='APLICADA' and json.loads(r[2])['estado']=='APLICADA':
            raise ValueError('A correção já foi aplicada. Confira a validação ou reverta antes de reaplicar.')
        data=_agora()
        con.execute('INSERT INTO TG_REVISOES VALUES(?,?,?,?,?,?)',(rev,uid,tipo,esperada,data,_json(dados)))
    return dict(dados,uuid=uid,rev=rev,tipo=tipo,anterior=esperada,data_utc=data)


def salvar_separacao_modelbuilder(caminho,projeto,hipotese,dados,relacao,uid,esperada):
    """Grava a relação, a hipótese derivada e a decisão na mesma transação."""
    from .correcao_modelbuilder import TIPO, validar

    rel_uid,rel_rev,hip_uid,hip_rev,dec_rev=[uuid4().hex for _ in range(5)]
    data=_agora()
    with closing(sqlite3.connect(caminho)) as con, con:
        con.execute('PRAGMA foreign_keys=ON')
        con.execute('BEGIN IMMEDIATE')
        _identidade(con,projeto)
        linha=con.execute("SELECT dados FROM TG_REVISOES WHERE tipo='HIPOTESE' AND rev=? AND uuid=?",
                         (hipotese['rev'],hipotese['uuid'])).fetchone()
        if not linha:
            raise ValueError('A hipótese de referência não está disponível.')
        _conferir_correcao(con,uid,esperada,TIPO)
        h=json.loads(linha[0])
        if h.get('formato')!=2 or h.get('projeto_uid')!=projeto:
            raise ValueError('Crie uma hipótese atual com revisões fixadas para poder derivá-la.')
        vinculos=h['vinculos']
        if (ant:=relacao.get('substitui_na_derivacao')):
            if vinculos.get(ant['uuid'])!=ant['rev']:
                raise ValueError('A relação exclusiva diverge da hipótese de referência.')
            vinculos={u:r for u,r in vinculos.items() if u!=ant['uuid']}
        vinculos[rel_uid]=rel_rev
        h.update(nome=h['nome']+' · separar extremidades '+dados['elemento_uid'][:8],
                 hipotese_origem=hipotese,vinculos=vinculos,selecionados=list(vinculos))
        dados=dict(dados,nova_hipotese={'uuid':hip_uid,'rev':hip_rev},relacao_uid=rel_uid)
        validar(dados,projeto)
        con.executemany('INSERT INTO TG_REVISOES VALUES(?,?,?,?,?,?)',[
            (rel_rev,rel_uid,'CONEXAO',None,data,_json(dict(relacao,procedencia_relacao='DERIVADA'))),
            (hip_rev,hip_uid,'HIPOTESE',None,data,_json(h)),
            (dec_rev,uid,TIPO,esperada,data,_json(dados)),
        ])
    return dict(dados,uuid=uid,rev=dec_rev,tipo=TIPO,anterior=esperada,data_utc=data)


def _conferir_correcao(con,uid,esperada,tipo):
    atual=con.execute('SELECT rev,tipo,dados FROM TG_REVISOES WHERE uuid=? ORDER BY rowid DESC LIMIT 1',(uid,)).fetchone()
    if (atual[:2] if atual else None)!=((esperada,tipo) if esperada else None):
        raise ValueError('A decisão foi revisada por outra sessão. Reabra a correção.')
    if atual and json.loads(atual[2]).get('estado')=='APLICADA':
        raise ValueError('A decisão já foi aplicada. Reabra a hipótese derivada ou reverta a decisão.')


def salvar_resolucao_modelbuilder(caminho,projeto,hipotese,dados,plano,uid,esperada):
    """Anexa as revisões das ligações, a hipótese derivada e a decisão atomicamente."""
    from .correcao_modelbuilder import TIPO, validar

    data=_agora()
    hip_uid,hip_rev,dec_rev=[uuid4().hex for _ in range(3)]
    with closing(sqlite3.connect(caminho)) as con, con:
        con.execute('PRAGMA foreign_keys=ON')
        con.execute('BEGIN IMMEDIATE')
        _identidade(con,projeto)
        _conferir_correcao(con,uid,esperada,TIPO)
        h=con.execute("SELECT rev,dados FROM TG_REVISOES WHERE tipo='HIPOTESE' AND uuid=? ORDER BY rowid DESC LIMIT 1",
                      (hipotese['uuid'],)).fetchone()
        if not h or h[0]!=hipotese['rev']:
            raise ValueError('A hipótese de referência foi alterada. Abra uma execução da revisão atual.')
        hip=json.loads(h[1])
        if hip.get('formato')!=2 or hip.get('projeto_uid')!=projeto or not plano['operacoes']:
            raise ValueError('A aplicação exige uma hipótese salva e alterações confirmadas.')
        for u,rev in plano['revisoes'].items():
            atual=con.execute("SELECT rev FROM TG_REVISOES WHERE uuid=? AND tipo='CONEXAO' ORDER BY rowid DESC LIMIT 1",
                              (u,)).fetchone()
            if (atual[0] if atual else None)!=rev:
                raise ValueError('Uma ligação foi revisada por outra sessão. Reabra a prévia.')
        vinculos=dict(hip['vinculos'])
        for u,op in plano['operacoes'].items():
            if not op['incluir']:
                vinculos.pop(u,None)
                continue
            rev=op['rev']
            if op['dados'] is not None:
                nova={k:v for k,v in op['dados'].items() if k not in ('uuid','rev','tipo','anterior','data_utc')}
                if nova.get('decisao') not in DECISOES or nova.get('situacao') not in SITUACOES:
                    raise ValueError('Uma revisão proposta de ligação é inválida.')
                if rev!=op['antecessora']:
                    raise ValueError('A alteração não se baseia na revisão vigente da ligação.')
                from .procedencia_conexoes import procedencia
                nova['procedencia_relacao']=procedencia(dict(nova,tipo='CONEXAO'))
                rev=uuid4().hex
                con.execute('INSERT INTO TG_REVISOES VALUES(?,?,?,?,?,?)',
                            (rev,u,'CONEXAO',op['antecessora'],data,_json(nova)))
            vinculos[u]=rev
        hip.update(nome=hip['nome']+' · revisar ligações '+dados['elemento_uid'][:8],
                   hipotese_origem={k:hipotese[k] for k in ('uuid','rev')},vinculos=vinculos,selecionados=list(vinculos))
        dados=dict(dados,operacao='CONFLITOS',assinatura_plano=plano['assinatura'],
                   decisoes=plano['escolhas'],consolidada_em=plano['consolidada_em'],
                   notas_ligacoes=plano.get('notas',{}),hipotese_origem=hip['hipotese_origem'],
                   nova_hipotese={'uuid':hip_uid,'rev':hip_rev})
        if plano.get('separacao'):
            dados['excecao_agrupamento']=plano['separacao']
        validar(dados,projeto)
        con.executemany('INSERT INTO TG_REVISOES VALUES(?,?,?,?,?,?)',[
            (hip_rev,hip_uid,'HIPOTESE',None,data,_json(hip)),
            (dec_rev,uid,TIPO,esperada,data,_json(dados)),
        ])
    return dict(dados,uuid=uid,rev=dec_rev,tipo=TIPO,anterior=esperada,data_utc=data)


def selecionar(registros, ids):
    """A execução recebe a revisão exata de cada relação explicitamente marcada."""
    ativos=[]
    for uid in ids:
        r=registros.get(uid)
        if not r or r['tipo'] not in ('ORIGEM','CONEXAO','PIPE') or not r.get('habilitado',True) or r.get('excluido'):
            raise ValueError('Uma relação selecionada foi removida ou desabilitada. Revise a hipótese.')
        ativos.append(r)
    return ativos


def salvar_execucao(caminho, resultado, cancelar=None):
    return _salvar_snapshot(caminho,resultado,'TG_EXECUCAO',cancelar)


def salvar_estrutura(caminho, resultado, cancelar=None):
    return _salvar_snapshot(caminho,resultado,'TG_ESTRUTURA',cancelar)


def _salvar_snapshot(caminho, resultado, tabela, cancelar):
    caminho=Path(caminho)
    temporario=caminho.with_name('.preparando_'+uuid4().hex+'.gpkg')
    try:
        verificar_cancelamento(cancelar)
        _criar_gpkg(temporario)
        with closing(sqlite3.connect(temporario)) as con, con:
            con.execute(f'''CREATE TABLE {tabela}(uuid TEXT PRIMARY KEY,projeto_uid TEXT NOT NULL,
                nome TEXT NOT NULL,data_utc TEXT NOT NULL,schema INTEGER NOT NULL,snapshot TEXT NOT NULL)''')
            meta=resultado['uuid'],resultado['projeto_uid'],resultado['nome'],resultado['data_utc'],1
            con.execute(f'INSERT INTO {tabela} VALUES(?,?,?,?,?,?)',(*meta,_json(resultado)))
            from .trabalhos_projeto import resumo_gis
            con.execute('CREATE TABLE TG_RESUMO(uuid TEXT PRIMARY KEY, dados TEXT NOT NULL)')
            con.execute('INSERT INTO TG_RESUMO VALUES(?,?)',(resultado['uuid'],_json(resumo_gis(resultado))))
            _registrar(con,'TG_RESUMO')
            _registrar(con,tabela);_verificar(con)
        verificar_cancelamento(cancelar)
        publicar(temporario,caminho)
    finally:
        temporario.unlink(missing_ok=True)


def carregar(caminho, uid, projeto_uid):
    return _carregar_snapshot(caminho,uid,projeto_uid,'TG_EXECUCAO')


def carregar_estrutura(caminho, uid, projeto_uid):
    return _carregar_snapshot(caminho,uid,projeto_uid,'TG_ESTRUTURA')


def _carregar_snapshot(caminho, uid, projeto_uid, tabela):
    with abrir_ro(caminho) as con:
        r=con.execute(f'SELECT uuid,projeto_uid,schema,snapshot FROM {tabela}').fetchone()
        if r is None or r[:3]!=(uid,projeto_uid,1):
            raise ValueError('A execução pertence a outro projeto ou usa versão incompatível.')
        d=json.loads(r[3])
        if (d.get('uuid'),d.get('projeto_uid'))!=(uid,projeto_uid):
            raise ValueError('O conteúdo do trabalho diverge da sua identidade.')
        if tabela=='TG_ESTRUTURA' and (d.get('foto',{}).get('uuid'),d.get('foto',{}).get('projeto_uid'))!=(
                d.get('topologia_uid'),projeto_uid):
            raise ValueError('A fotografia topológica incorporada diverge da execução de origem.')
        return d
