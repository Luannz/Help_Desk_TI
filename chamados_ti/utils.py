import threading
from django.conf import settings
from django.core.mail import send_mail
from django.urls import reverse
from django.contrib.auth import get_user_model
from django.utils import timezone

Usuario = get_user_model()


def _montar_url_chamado(chamado, domain=None, is_secure=False):
    protocolo = 'https' if is_secure else 'http'
    host = domain or '192.168.2.4:8000'
    caminho = reverse('detalhe_chamado', kwargs={'chamado_id': chamado.pk})
    return f'{protocolo}://{host}{caminho}'


def _enviar_email_thread(assunto, mensagem, remetente, destinatarios):
    try:
        send_mail(
            subject=assunto,
            message=mensagem,
            from_email=remetente,
            recipient_list=destinatarios,
            fail_silently=False,
        )
    except Exception as e:
        print(f'Erro ao enviar e-mail em segundo plano: {e}')


def _disparar_email(assunto, mensagem, destinatarios):
    emails_validos = [email for email in destinatarios if email]
    if not emails_validos:
        return

    remetente = getattr(settings, 'DEFAULT_FROM_EMAIL', 'no-reply@tenislynd.com')
    thread = threading.Thread(
        target=_enviar_email_thread,
        args=(assunto, mensagem, remetente, emails_validos),
        daemon=True,
    )
    thread.start()


def notificar_solicitante_chamado_criado(chamado, domain=None, is_secure=False):
    if not chamado.solicitante or not chamado.solicitante.email:
        return

    titulo = (
        chamado.subcategoria_duvida
        or (str(chamado.equipamento) if chamado.equipamento else chamado.get_tipo_display())
    )
    link = _montar_url_chamado(chamado, domain=domain, is_secure=is_secure)
    nome = chamado.solicitante.get_full_name() or chamado.solicitante.username
    setor = chamado.setor.nome if chamado.setor else 'Não informado'

    assunto = f'[Chamado #{chamado.pk}] Novo chamado aberto: {titulo}'
    mensagem = (
        f'Olá, {nome}!\n\n'
        f'Seu chamado foi aberto com sucesso.\n\n'
        f'Detalhes:\n'
        f'- ID: #{chamado.pk}\n'
        f'- Tipo: {chamado.get_tipo_display()}\n'
        f'- Título / Subcategoria: {titulo}\n'
        f'- Prioridade: {chamado.get_prioridade_display()}\n'
        f'- Setor: {setor}\n'
        f'- Status: {chamado.get_status_display()}\n'
        f'- Descrição: {chamado.descricao}\n\n'
        f'Acompanhe o chamado em: {link}\n\n'
        f'Equipe de Suporte'
    )
    _disparar_email(assunto, mensagem, [chamado.solicitante.email])


def notificar_agentes_novo_chamado(chamado, domain=None, is_secure=False):
    agentes = [u for u in Usuario.objects.filter(is_active=True).exclude(email='') if u.is_agente and u.pk != chamado.solicitante_id]
    destinatarios = [u.email for u in agentes]
    if not destinatarios:
        return

    titulo = (
        chamado.subcategoria_duvida
        or (str(chamado.equipamento) if chamado.equipamento else chamado.get_tipo_display())
    )
    link = _montar_url_chamado(chamado, domain=domain, is_secure=is_secure)
    solicitante = chamado.solicitante.get_full_name() or chamado.solicitante.username
    setor = chamado.setor.nome if chamado.setor else 'Não informado'

    assunto = f'[Chamado #{chamado.pk}] Novo chamado aberto ({chamado.get_prioridade_display()})'
    mensagem = (
        f'Um novo chamado foi aberto no sistema.\n\n'
        f'Detalhes:\n'
        f'- ID: #{chamado.pk}\n'
        f'- Solicitante: {solicitante}\n'
        f'- Setor: {setor}\n'
        f'- Tipo: {chamado.get_tipo_display()}\n'
        f'- Título / Subcategoria: {titulo}\n'
        f'- Prioridade: {chamado.get_prioridade_display()}\n'
        f'- Descrição: {chamado.descricao}\n\n'
        f'Ver chamado: {link}\n\n'
        f'Sistema de Chamados TI'
    )
    _disparar_email(assunto, mensagem, destinatarios)


def notificar_atualizacao_chamado(
    chamado,
    atualizado_por=None,
    status_alterado=False,
    previsao_alterada=False,
    domain=None,
    is_secure=False,
):
    if not status_alterado and not previsao_alterada:
        return

    autor_id = atualizado_por.pk if atualizado_por else None
    destinatarios = []
    vistos = set()

    def adicionar_destinatario(usuario):
        if not usuario or not usuario.email:
            return
        if autor_id and usuario.pk == autor_id:
            return
        email_normalizado = usuario.email.strip().lower()
        if email_normalizado and email_normalizado not in vistos:
            vistos.add(email_normalizado)
            destinatarios.append(usuario.email.strip())

    # 1. Solicitante do chamado
    adicionar_destinatario(chamado.solicitante)

    # 2. Agentes ativos com e-mail
    for agente in Usuario.objects.filter(is_active=True).exclude(email=''):
        if agente.is_agente:
            adicionar_destinatario(agente)

    if not destinatarios:
        return

    titulo = (
        chamado.subcategoria_duvida
        or (str(chamado.equipamento) if chamado.equipamento else chamado.get_tipo_display())
    )
    link = _montar_url_chamado(chamado, domain=domain, is_secure=is_secure)
    nome_solicitante = (
        (chamado.solicitante.get_full_name() or chamado.solicitante.username)
        if chamado.solicitante
        else 'Não informado'
    )
    status_atual = chamado.get_status_display()
    responsavel = (
        (atualizado_por.get_full_name() or atualizado_por.username)
        if atualizado_por
        else 'Equipe de Suporte'
    )

    if status_alterado and previsao_alterada:
        tipo_atualizacao = f'Status ({status_atual}) e previsão de atendimento'
    elif status_alterado:
        tipo_atualizacao = f'Status alterado para {status_atual}'
    else:
        tipo_atualizacao = 'Nova previsão de atendimento'

    assunto = f'[Chamado #{chamado.pk}] Atualização: {tipo_atualizacao} - {titulo}'

    linha_previsao = ''
    if previsao_alterada and chamado.previsao_atendimento:
        linha_previsao = f'- Previsão de atendimento: {chamado.previsao_atendimento}\n'

    mensagem = (
        f'Olá!\n\n'
        f'Houve uma atualização no chamado #{chamado.pk}, feita por {responsavel}.\n'
        f'Tipo de atualização: {tipo_atualizacao}\n\n'
        f'Detalhes:\n'
        f'- ID: #{chamado.pk}\n'
        f'- Solicitante: {nome_solicitante}\n'
        f'- Título / Subcategoria: {titulo}\n'
        f'- Status atual: {status_atual}\n'
        f'- Atualizado por: {responsavel}\n'
        f'{linha_previsao}'
        f'\nAcesse o chamado em: {link}\n\n'
        f'Sistema de Chamados'
    )

    _disparar_email(assunto, mensagem, destinatarios)

def notificar_nova_mensagem_chamado(chamado, mensagem_obj, autor=None, domain=None, is_secure=False):
    autor_obj = autor or getattr(mensagem_obj, 'autor', None)
    if not autor_obj:
        return

    if getattr(autor_obj, 'is_agente', False):
        if not chamado.solicitante or not chamado.solicitante.email:
            return
        destinatarios = [chamado.solicitante.email]
    else:
        destinatarios = list(
            chamado.agentes.filter(is_active=True)
            .exclude(email='')
            .exclude(pk=autor_obj.pk)
            .values_list('email', flat=True)
        )
        if not destinatarios:
            return

    titulo = (
        chamado.subcategoria_duvida
        or (str(chamado.equipamento) if chamado.equipamento else chamado.get_tipo_display())
    )
    link = _montar_url_chamado(chamado, domain=domain, is_secure=is_secure)
    nome_autor = autor_obj.get_full_name() or autor_obj.username
    texto_msg = getattr(mensagem_obj, 'texto', '') or ''
    qtd_anexos = mensagem_obj.anexos.count() if hasattr(mensagem_obj, 'anexos') else 0
    linha_anexos = f'- Anexos: {qtd_anexos}\n' if qtd_anexos else ''

    assunto = f'[Chamado #{chamado.pk}] Nova mensagem de {nome_autor} - {titulo}'
    corpo = (
        f'Nova mensagem no chamado #{chamado.pk}.\n\n'
        f'Detalhes:\n'
        f'- ID: #{chamado.pk}\n'
        f'- Título / Subcategoria: {titulo}\n'
        f'- Enviado por: {nome_autor}\n'
        f'{linha_anexos}'
        f'- Mensagem:\n{texto_msg}\n\n'
        f'Ver conversa em: {link}\n\n'
        f'Equipe de Suporte'
    )

    _disparar_email(assunto, corpo, destinatarios)