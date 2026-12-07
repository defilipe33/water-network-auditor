"""Avaliação das omissões deliberadas no escopo de um pacote ModelBuilder."""

from collections import defaultdict

from auditoria_fronteiras.modelos import verificar_cancelamento

CAMPOS = ('uid','original','parte','inicio','fim','gis_id','label','camada','participacao','exportacao',
          'atividade','funcao','procedencia','decisao_perfil','justificativa_exportacao')


def conferir(previa,pipes,associacoes,cancelar):
    omitidos={p['uid']:p for p in pipes if p.get('exportacao')=='EXCLUIR'}
    pendencias=[]
    for uid in previa['manifesto'].get('decisoes_exportacao_sem_correspondencia',()):
        pendencias.append(dict(tipo='PIPE',uid=uid,classe='ESCOPO',gravidade='AVISO',
            codigo='DECISAO_PERFIL_SEM_REFERENCIA',motivo='Decisão de perfil sem correspondência no inventário atual.',
            solucao='Confira o Pipe original ou o intervalo do segmento antes de reutilizar a decisão.'))
    incluidos=[dict(p,exportacao='INCLUIR') for p in pipes if p['uid'] not in omitidos]
    if not omitidos:return previa,incluidos,[],pendencias
    antigos=defaultdict(list)
    restantes=defaultdict(list)
    for p in omitidos.values():antigos[p['parte']].append(p)
    for p in incluidos:restantes[p['parte']].append(p)

    def sem_suporte(u,f):
        return (any(p['inicio']<=f<=p['fim'] for p in antigos.get(u,())) and
                not any(p['inicio']<=f<=p['fim'] for p in restantes.get(u,())))

    for p in omitidos.values():
        verificar_cancelamento(cancelar)
        pendencias.append(dict(tipo='PIPE',uid=p['uid'],classe='ESCOPO',gravidade='AVISO',
            gis_id=p.get('gis_id'),camada=p.get('camada'),original=p['original'],parte=p['parte'],
            inicio=p['inicio'],fim=p['fim'],codigo='OMITIDO_PELO_PERFIL',
            motivo='Omitido por decisão do perfil. '+p.get('justificativa_exportacao',''),
            solucao='Revise Exportar no gerenciador de participação das tubulações.'))
    for a in associacoes:
        if a['tipo_elemento']=='PIPE' and a['elemento_uid'] in omitidos:
            pendencias.append(dict(tipo='PIPE',uid=a['elemento_uid'],classe='ESCOPO',gravidade='AVISO',
                codigo='MEMBRO_OMITIDO_PELO_PERFIL',motivo=f"Conjunto {a['nome']} tem um membro omitido.",
                solucao='A associação histórica será mantida no pacote sem Label de importação.'))
    for r in previa['operacoes']:
        if r['tipo']=='PIPE' and any(sem_suporte(u,f) for u,f in r.get('portas',())):
            pendencias.append(dict(tipo='PIPE',uid=r['uuid'],classe='ESCOPO',gravidade='AVISO',
                codigo='INTERLIGACAO_SEM_SUPORTE',motivo='Extremidade da interligação depende de um Pipe omitido.',
                solucao='Confira as extremidades no pacote. A decisão só omite os Pipes explicitamente excluídos.'))
    equipamentos=[]
    for e in previa['equipamentos']:
        verificar_cancelamento(cancelar)
        manual=e.get('associacao_modelagem') or {}
        portas=[p for d in e.get('declaracoes',()) for p in d.get('portas',())]
        if manual.get('parte') and not e.get('associacao_invalida') and not e.get('sem_associacao_modelagem'):
            portas.append((manual['parte'],manual['fracao']))
        if (any(sem_suporte(u,f) for u,f in portas) or
                any(manual.get(k) in omitidos for k in ('montante','jusante'))):
            equipamentos.append(dict(e,associacao_invalida='O perfil omitiu suporte topológico deste equipamento. '
                'Confira a associação e a orientação. O equipamento permanece no inventário.'))
        else:equipamentos.append(e)
    participavam=sum(p.get('participacao')=='INCLUIDO' for p in omitidos.values())
    if participavam:
        pendencias.append(dict(tipo='CADASTRO',uid=None,classe='ESCOPO',gravidade='AVISO',
            codigo='TOPOLOGIA_EXPORTADA_DIFERE',motivo=f'{participavam} Pipes ou segmentos da hipótese foram omitidos.',
            solucao='Compare a rede GIS analisada e o pacote antes de usá-lo no ModelBuilder.'))
    return dict(previa,equipamentos=equipamentos),incluidos,[{k:p.get(k) for k in CAMPOS} for p in omitidos.values()],pendencias
