from django.contrib import admin

from .models import BloqueioHorario, Reserva


@admin.register(Reserva)
class ReservaAdmin(admin.ModelAdmin):
    list_display = ['usuario', 'espaco', 'data', 'hora_inicio', 'hora_fim', 'status']
    list_filter = ['status', 'data']
    search_fields = ['usuario__username', 'espaco__nome']


@admin.register(BloqueioHorario)
class BloqueioHorarioAdmin(admin.ModelAdmin):
    list_display = ['espaco', 'data', 'hora_inicio', 'hora_fim', 'motivo', 'criado_por']
    list_filter = ['espaco', 'data']
    search_fields = ['espaco__nome', 'motivo']
