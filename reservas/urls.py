from django.urls import path
from . import views

urlpatterns = [
    path('solicitar/', views.solicitar_reserva, name='solicitar_reserva'),

    path('minhas-reservas/', views.minhas_reservas, name='minhas_reservas'),

    path('pendentes/', views.reservas_pendentes, name='reservas_pendentes'),

    path('espaco/<int:espaco_id>/semana/', views.reservas_do_espaco, name='reservas_do_espaco'),

    path('bloqueios/', views.listar_bloqueios, name='listar_bloqueios'),

    path('bloqueios/novo/', views.bloquear_horario, name='bloquear_horario'),

    path('bloqueios/<int:id>/remover/', views.remover_bloqueio, name='remover_bloqueio'),

    path('notificacoes/lidas/', views.marcar_todas_notificacoes_lidas, name='marcar_todas_notificacoes_lidas'),

    path('notificacoes/<int:id>/lida/', views.marcar_notificacao_lida, name='marcar_notificacao_lida'),

    path('<int:id>/aprovar/', views.aprovar_reserva, name='aprovar_reserva'),

    path('<int:id>/recusar/', views.recusar_reserva, name='recusar_reserva'),

    path('<int:id>/cancelar/', views.cancelar_reserva, name='cancelar_reserva'),
]
