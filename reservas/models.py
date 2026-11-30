from django.conf import settings
from django.db import models


class Reserva(models.Model):
    """Reserva de um espaço no campus por um usuário em um período determinado."""

    class Status(models.TextChoices):
        APROVADA = 'APROVADA', 'Aprovada'
        PENDENTE = 'PENDENTE', 'Pendente'
        RECUSADA = 'RECUSADA', 'Recusada'
        CANCELADA = 'CANCELADA', 'Cancelada'

    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='reservas',
    )
    espaco = models.ForeignKey(
        'espacos.Espaco',
        on_delete=models.CASCADE,
        related_name='reservas',
    )
    data = models.DateField()
    hora_inicio = models.TimeField()
    hora_fim = models.TimeField()
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDENTE,
    )

    class Meta:
        verbose_name = 'Reserva'
        verbose_name_plural = 'Reservas'
        ordering = ['-data', 'hora_inicio']

    def __str__(self):
        return f"{self.usuario} - {self.espaco} ({self.data})"


class BloqueioHorarioQuerySet(models.QuerySet):
    """Consultas reutilizáveis de bloqueios."""

    def no_intervalo(self, espaco, data, hora_inicio, hora_fim):
        """Bloqueios do espaço, na data, que se sobrepõem ao intervalo dado."""
        return self.filter(
            espaco=espaco,
            data=data,
            hora_inicio__lt=hora_fim,
            hora_fim__gt=hora_inicio,
        )


class BloqueioHorario(models.Model):
    """Período em que um administrador bloqueia um espaço (manutenção, evento etc.)."""

    espaco = models.ForeignKey(
        'espacos.Espaco',
        on_delete=models.CASCADE,
        related_name='bloqueios',
    )
    data = models.DateField()
    hora_inicio = models.TimeField()
    hora_fim = models.TimeField()
    motivo = models.CharField(max_length=200)
    criado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='bloqueios_criados',
    )
    criado_em = models.DateTimeField(auto_now_add=True)

    objects = BloqueioHorarioQuerySet.as_manager()

    class Meta:
        verbose_name = 'Bloqueio de horário'
        verbose_name_plural = 'Bloqueios de horário'
        ordering = ['data', 'hora_inicio']

    def reservas_afetadas(self):
        """Reservas pendentes ou aprovadas que coincidem com este bloqueio."""
        return Reserva.objects.filter(
            espaco=self.espaco,
            data=self.data,
            hora_inicio__lt=self.hora_fim,
            hora_fim__gt=self.hora_inicio,
            status__in=[
                Reserva.Status.PENDENTE,
                Reserva.Status.APROVADA,
            ],
        )

    def __str__(self):
        return f"{self.espaco} bloqueado ({self.data} {self.hora_inicio:%H:%M}-{self.hora_fim:%H:%M})"


class Notificacao(models.Model):
    """Notificação enviada a um usuário do sistema."""

    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='notificacoes',
    )
    mensagem = models.TextField()
    lida = models.BooleanField(default=False)
    data = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Notificação'
        verbose_name_plural = 'Notificações'
        ordering = ['-data']

    def __str__(self):
        return f"{self.usuario} - {self.mensagem[:50]}"
