"""Procedência independente do veredito e da participação na hipótese."""

ROTULOS = {'CADASTRO': 'Cadastro', 'INFERENCIA': 'Inferência',
           'USUARIO': 'Usuário', 'DERIVADA': 'Derivada'}


def procedencia(r):
    valor = r.get('procedencia_relacao')
    if valor in ROTULOS:
        return valor
    if r.get('excecao_agrupamento'):
        return 'DERIVADA'
    if r.get('candidato') or r.get('candidata_origem') or r.get('tipo') in (
            'CONEXAO_T', 'EXTREMIDADES_PROXIMAS', 'CRUZAMENTO'):
        return 'INFERENCIA'
    if r.get('situacao') == 'CADASTRADA' or r.get('tipo') == 'ORIGEM':
        return 'CADASTRO'
    if r.get('tipo') in ('CONEXAO', 'PIPE'):
        return 'USUARIO'
    return 'DERIVADA'


def nome_conexao(r, padrao=None):
    u = r.get('uuid') or r.get('uid') or ''
    texto = r.get('nome') or padrao or f'CON_{u[:10]}'
    if r.get('tipo') == 'CONEXAO' and procedencia(r) == 'USUARIO' and not texto.upper().endswith('_USR'):
        return texto+'_USR'
    return texto
