from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import NoReverseMatch, reverse
from django.utils import timezone

from datetime import date, datetime, time, timedelta
from espacos.models import Espaco

from .forms import BloqueioHorarioForm, SolicitacaoReservaForm
from .models import BloqueioHorario, Notificacao, Reserva
from usuarios.views import perfis_permitidos


def _pagina_de_volta():
    # Volta para "Minhas reservas" quando ela existir
    try:
        return reverse('minhas_reservas')
    except NoReverseMatch:
        return reverse('inicio')


def _notificar_solicitante(reserva):
    status = {
        Reserva.Status.APROVADA: 'aprovada',
        Reserva.Status.RECUSADA: 'recusada',
        Reserva.Status.CANCELADA: 'cancelada',
    }[reserva.status]
    Notificacao.objects.create(
        usuario=reserva.usuario,
        mensagem=(
            f'Sua reserva do espaço {reserva.espaco.nome}, para '
            f'{reserva.data:%d/%m/%Y} das {reserva.hora_inicio:%H:%M} '
            f'às {reserva.hora_fim:%H:%M}, foi {status}.'
        ),
    )


@login_required
def marcar_notificacao_lida(request, id):
    """Marca uma notificação do próprio usuário como lida."""
    if request.method == 'POST':
        Notificacao.objects.filter(
            id=id, usuario=request.user
        ).update(lida=True)

    return redirect('inicio')


@login_required
def marcar_todas_notificacoes_lidas(request):
    """Marca todas as notificações do usuário como lidas."""
    if request.method == 'POST':
        Notificacao.objects.filter(
            usuario=request.user, lida=False
        ).update(lida=True)

    return redirect('inicio')


@login_required
def cancelar_reserva(request, id):
    """SCRUM-35: o próprio usuário cancela uma reserva pendente ou aprovada."""
    reserva = get_object_or_404(Reserva, id=id, usuario=request.user)

    if reserva.status == Reserva.Status.CANCELADA:
        messages.info(request, 'Esta reserva já estava cancelada.')
        return redirect(_pagina_de_volta())

    if reserva.status not in (Reserva.Status.PENDENTE, Reserva.Status.APROVADA):
        messages.error(
            request,
            'Somente reservas pendentes ou aprovadas podem ser canceladas.'
        )
        return redirect(_pagina_de_volta())

    if request.method == 'POST':
        reserva.status = Reserva.Status.CANCELADA
        reserva.save()
        _notificar_solicitante(reserva)
        messages.success(request, 'Reserva cancelada com sucesso.')
        return redirect(_pagina_de_volta())

    return render(request, 'reservas/cancelar.html', {'reserva': reserva})


@login_required
def solicitar_reserva(request):
    """SCRUM-30: permite que um usuário autenticado solicite uma reserva."""

    if request.method == 'POST':
        form = SolicitacaoReservaForm(request.POST)

        if form.is_valid():
            reserva = form.save(commit=False)

            # Associa a reserva ao usuário autenticado.
            reserva.usuario = request.user

            # O status inicial é PENDENTE.
            # O signal do SCRUM-32 confirma automaticamente professores.
            reserva.status = Reserva.Status.PENDENTE

            reserva.save()

            messages.success(
                request,
                'Solicitação de reserva realizada com sucesso!'
            )

            return redirect('inicio')

    else:
        form = SolicitacaoReservaForm()

    return render(
        request,
        'reservas/solicitar.html',
        {'form': form}
    )


@login_required
def minhas_reservas(request):
    reservas = Reserva.objects.filter(
        usuario=request.user
    ).select_related('espaco')

    return render(
        request,
        'reservas/minhas_reservas.html',
        {'reservas': reservas}
    )


@login_required
@perfis_permitidos('ADMINISTRADOR')
def reservas_pendentes(request):
    reservas = Reserva.objects.filter(
        status=Reserva.Status.PENDENTE
    ).select_related('usuario', 'espaco').order_by('data', 'hora_inicio')

    return render(
        request,
        'reservas/pendentes.html',
        {'reservas': reservas}
    )


@login_required
@perfis_permitidos('ADMINISTRADOR')
def aprovar_reserva(request, id):
    if request.method != 'POST':
        return redirect('reservas_pendentes')

    reserva = get_object_or_404(
        Reserva,
        id=id,
        status=Reserva.Status.PENDENTE
    )

    # Não aprova reserva cujo horário foi bloqueado depois da solicitação.
    bloqueio = BloqueioHorario.objects.no_intervalo(
        reserva.espaco, reserva.data, reserva.hora_inicio, reserva.hora_fim
    ).first()

    if bloqueio:
        messages.error(
            request,
            'Não é possível aprovar: o horário está bloqueado '
            f'({bloqueio.hora_inicio:%H:%M} às {bloqueio.hora_fim:%H:%M}'
            f' - {bloqueio.motivo}). Recuse a reserva.'
        )
        return redirect('reservas_pendentes')

    # Não aprova reserva cujo horário já começou.
    inicio = datetime.combine(reserva.data, reserva.hora_inicio)
    if inicio <= timezone.localtime().replace(tzinfo=None):
        messages.error(
            request,
            'Não é possível aprovar: o horário desta reserva já passou.'
        )
        return redirect('reservas_pendentes')

    reserva.status = Reserva.Status.APROVADA
    reserva.save()
    _notificar_solicitante(reserva)

    messages.success(request, 'Reserva aprovada com sucesso!')
    return redirect('reservas_pendentes')


@login_required
@perfis_permitidos('ADMINISTRADOR')
def recusar_reserva(request, id):
    if request.method != 'POST':
        return redirect('reservas_pendentes')

    reserva = get_object_or_404(
        Reserva,
        id=id,
        status=Reserva.Status.PENDENTE
    )

    reserva.status = Reserva.Status.RECUSADA
    reserva.save()
    _notificar_solicitante(reserva)

    messages.success(request, 'Reserva recusada com sucesso!')
    return redirect('reservas_pendentes')


# Situações possíveis de um horário no calendário semanal.
LIVRE = 'livre'
OCUPADO = 'ocupado'
PENDENTE = 'pendente'
BLOQUEADO = 'bloqueado'

ROTULOS_SITUACAO = {
    LIVRE: 'Livre',
    OCUPADO: 'Ocupado',
    PENDENTE: 'Ocupado (pendente)',
    BLOQUEADO: 'Bloqueado',
}


def _sobrepoe(item, inicio_intervalo, fim_intervalo):
    """Indica se reserva/bloqueio ocupa parte do intervalo de uma hora."""
    return (
        item.hora_fim > inicio_intervalo
        and (fim_intervalo is None or item.hora_inicio < fim_intervalo)
    )


def situacao_do_horario(reservas, bloqueios):
    """Classifica um intervalo do calendário.

    - bloqueado: um administrador bloqueou o horário (tem prioridade);
    - ocupado: existe reserva aprovada no intervalo;
    - pendente: só existem reservas pendentes no intervalo;
    - livre: nenhum dos casos acima.
    """
    if bloqueios:
        return BLOQUEADO

    if any(r.status == Reserva.Status.APROVADA for r in reservas):
        return OCUPADO

    if reservas:
        return PENDENTE

    return LIVRE


@login_required
def reservas_do_espaco(request, espaco_id):
    espaco = get_object_or_404(Espaco, id=espaco_id)

    # Identifica a data de referência
    data_referencia = request.GET.get('semana')

    if data_referencia:
        try:
            data_referencia = date.fromisoformat(data_referencia)
        except ValueError:
            data_referencia = timezone.localdate()
    else:
        data_referencia = timezone.localdate()

    # Descobre o início e o fim da semana
    inicio_semana = data_referencia - timedelta(
        days=data_referencia.weekday()
    )

    fim_semana = inicio_semana + timedelta(days=6)

    # Busca as reservas daquele espaço na semana
    reservas = Reserva.objects.filter(
        espaco=espaco,
        data__range=[inicio_semana, fim_semana],
        status__in=[
            Reserva.Status.PENDENTE,
            Reserva.Status.APROVADA
        ]
    ).select_related('usuario').order_by('data', 'hora_inicio')

    # Calcula as semanas anterior e próxima
    semana_anterior = inicio_semana - timedelta(days=7)
    proxima_semana = inicio_semana + timedelta(days=7)
    # SCRUM-41: estrutura do calendário semanal.
    dias = [
        inicio_semana + timedelta(days=i)
        for i in range(7)
    ]

    reservas_semana = list(reservas)
    bloqueios_semana = list(BloqueioHorario.objects.filter(
        espaco=espaco,
        data__range=[inicio_semana, fim_semana],
    ))
    calendario = []

    # Horário local atual, sem fuso, para esmaecer horários que já passaram.
    agora = timezone.localtime().replace(tzinfo=None)

    for hora in range(24):
        inicio_intervalo = time(hora, 0)
        fim_intervalo = time(hora + 1, 0) if hora < 23 else None

        linha = {
            'horario': f'{hora:02d}:00',
            'celulas': [],
        }

        for dia in dias:
            reservas_intervalo = [
                reserva for reserva in reservas_semana
                if reserva.data == dia
                and _sobrepoe(reserva, inicio_intervalo, fim_intervalo)
            ]
            bloqueios_intervalo = [
                bloqueio for bloqueio in bloqueios_semana
                if bloqueio.data == dia
                and _sobrepoe(bloqueio, inicio_intervalo, fim_intervalo)
            ]

            situacao = situacao_do_horario(
                reservas_intervalo, bloqueios_intervalo
            )
            fim_celula = datetime.combine(dia, time(hora)) + timedelta(hours=1)

            linha['celulas'].append({
                'data': dia,
                'reservas': reservas_intervalo,
                'bloqueios': bloqueios_intervalo,
                'situacao': situacao,
                'rotulo': ROTULOS_SITUACAO[situacao],
                'passado': fim_celula <= agora,
            })

        calendario.append(linha)

    return render(request, 'reservas/semana_espaco.html', {
        'espaco': espaco,
        'reservas': reservas,
        'inicio_semana': inicio_semana,
        'fim_semana': fim_semana,
        'semana_anterior': semana_anterior,
        'proxima_semana': proxima_semana,
        'dias': dias,
        'calendario': calendario,
    })



@perfis_permitidos('ADMINISTRADOR')
def listar_bloqueios(request):
    """Lista os bloqueios de hoje em diante."""
    bloqueios = BloqueioHorario.objects.filter(
        data__gte=timezone.localdate()
    ).select_related('espaco', 'criado_por')

    return render(request, 'reservas/bloqueios.html', {
        'bloqueios': bloqueios,
    })


@perfis_permitidos('ADMINISTRADOR')
def bloquear_horario(request):
    """Administrador bloqueia um horário de um espaço."""
    if request.method == 'POST':
        form = BloqueioHorarioForm(request.POST)

        if form.is_valid():
            bloqueio = form.save(commit=False)
            bloqueio.criado_por = request.user
            bloqueio.save()

            messages.success(request, 'Horário bloqueado com sucesso!')

            afetadas = bloqueio.reservas_afetadas().count()

            if afetadas:
                messages.warning(
                    request,
                    f'Atenção: {afetadas} reserva(s) já existente(s) '
                    'coincide(m) com este bloqueio. Avise os solicitantes '
                    'ou recuse/cancele essas reservas.'
                )

            return redirect('listar_bloqueios')
    else:
        form = BloqueioHorarioForm(initial={
            'espaco': request.GET.get('espaco'),
        })

    return render(request, 'reservas/bloquear.html', {'form': form})


@perfis_permitidos('ADMINISTRADOR')
def remover_bloqueio(request, id):
    if request.method == 'POST':
        bloqueio = get_object_or_404(BloqueioHorario, id=id)
        bloqueio.delete()
        messages.success(request, 'Bloqueio removido. O horário está liberado.')

    return redirect('listar_bloqueios')
