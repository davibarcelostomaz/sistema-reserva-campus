from datetime import date

from django import forms
from django.utils import timezone

from .models import BloqueioHorario, Reserva


class SolicitacaoReservaForm(forms.ModelForm):
    class Meta:
        model = Reserva
        fields = ['espaco', 'data', 'hora_inicio', 'hora_fim']

        labels = {
            'espaco': 'Espaço',
            'data': 'Data da reserva',
            'hora_inicio': 'Horário de início',
            'hora_fim': 'Horário de término',
        }

        widgets = {
            'data': forms.DateInput(
                format='%Y-%m-%d',
                attrs={'type': 'date'}
            ),
            'hora_inicio': forms.TimeInput(
                format='%H:%M',
                attrs={'type': 'time'}
            ),
            'hora_fim': forms.TimeInput(
                format='%H:%M',
                attrs={'type': 'time'}
            ),
        }

    def clean(self):
        cleaned_data = super().clean()

        espaco = cleaned_data.get('espaco')
        data = cleaned_data.get('data')
        hora_inicio = cleaned_data.get('hora_inicio')
        hora_fim = cleaned_data.get('hora_fim')

        # Impede reservas em datas passadas.
        if data and data < date.today():
            self.add_error(
                'data',
                'Não é possível reservar uma data passada.'
            )

        # Impede reservas em horários de hoje que já passaram.
        agora = timezone.localtime()
        if (
            data
            and hora_inicio
            and data == agora.date()
            and hora_inicio <= agora.time()
        ):
            self.add_error(
                'hora_inicio',
                'Não é possível reservar um horário que já passou.'
            )

        # O horário final deve ser posterior ao inicial.
        if hora_inicio and hora_fim and hora_inicio >= hora_fim:
            self.add_error(
                'hora_fim',
                'O horário de término deve ser posterior ao início.'
            )

        # Verifica conflitos somente quando os campos são válidos.
        if (
            espaco
            and data
            and hora_inicio
            and hora_fim
            and not self.errors
        ):
            conflitos = Reserva.objects.filter(
                espaco=espaco,
                data=data,
                hora_inicio__lt=hora_fim,
                hora_fim__gt=hora_inicio,
                status__in=[
                    Reserva.Status.PENDENTE,
                    Reserva.Status.APROVADA,
                ],
            )

            # Evita conflito com a própria reserva em uma edição.
            if self.instance.pk:
                conflitos = conflitos.exclude(pk=self.instance.pk)

            if conflitos.exists():
                raise forms.ValidationError(
                    'Este espaço já possui uma reserva nesse '
                    'intervalo de horário. Escolha outro horário.'
                )

            # Horários bloqueados por um administrador não podem ser reservados.
            bloqueio = BloqueioHorario.objects.no_intervalo(
                espaco, data, hora_inicio, hora_fim
            ).first()

            if bloqueio:
                raise forms.ValidationError(
                    'Este horário está bloqueado pela administração '
                    f'({bloqueio.hora_inicio:%H:%M} às {bloqueio.hora_fim:%H:%M}'
                    f' - {bloqueio.motivo}). Escolha outro horário.'
                )

        return cleaned_data


class BloqueioHorarioForm(forms.ModelForm):
    """Formulário usado por administradores para bloquear um horário."""

    class Meta:
        model = BloqueioHorario
        fields = ['espaco', 'data', 'hora_inicio', 'hora_fim', 'motivo']

        labels = {
            'espaco': 'Espaço',
            'data': 'Data',
            'hora_inicio': 'Início do bloqueio',
            'hora_fim': 'Fim do bloqueio',
            'motivo': 'Motivo',
        }

        widgets = {
            'data': forms.DateInput(
                format='%Y-%m-%d',
                attrs={'type': 'date'}
            ),
            'hora_inicio': forms.TimeInput(
                format='%H:%M',
                attrs={'type': 'time'}
            ),
            'hora_fim': forms.TimeInput(
                format='%H:%M',
                attrs={'type': 'time'}
            ),
            'motivo': forms.TextInput(
                attrs={'placeholder': 'Ex.: manutenção dos computadores'}
            ),
        }

    def clean(self):
        cleaned_data = super().clean()

        espaco = cleaned_data.get('espaco')
        data = cleaned_data.get('data')
        hora_inicio = cleaned_data.get('hora_inicio')
        hora_fim = cleaned_data.get('hora_fim')

        if data and data < date.today():
            self.add_error('data', 'Não é possível bloquear uma data passada.')

        if hora_inicio and hora_fim and hora_inicio >= hora_fim:
            self.add_error(
                'hora_fim',
                'O fim do bloqueio deve ser posterior ao início.'
            )

        if (
            espaco
            and data
            and hora_inicio
            and hora_fim
            and not self.errors
        ):
            sobrepostos = BloqueioHorario.objects.no_intervalo(
                espaco, data, hora_inicio, hora_fim
            )

            if self.instance.pk:
                sobrepostos = sobrepostos.exclude(pk=self.instance.pk)

            if sobrepostos.exists():
                raise forms.ValidationError(
                    'Já existe um bloqueio para este espaço nesse intervalo.'
                )

        return cleaned_data
