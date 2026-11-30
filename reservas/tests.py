from datetime import date, timedelta, time

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from espacos.models import Espaco
from .forms import SolicitacaoReservaForm
from .models import BloqueioHorario, Notificacao, Reserva
from .views import situacao_do_horario


class SolicitacaoReservaFormTests(TestCase):

    def setUp(self):
        self.usuario = get_user_model().objects.create_user(
            username='aluno_teste',
            password='senha_teste_123'
        )

        self.espaco = Espaco.objects.create(
            nome='Laboratório de Teste',
            tipo='Laboratório',
            capacidade=30,
            recursos='Computadores',
            localizacao='Bloco A'
        )

        self.data_reserva = date.today() + timedelta(days=7)

        Reserva.objects.create(
            usuario=self.usuario,
            espaco=self.espaco,
            data=self.data_reserva,
            hora_inicio=time(14, 0),
            hora_fim=time(16, 0),
            status=Reserva.Status.PENDENTE
        )

    def criar_formulario(self, inicio, fim):
        return SolicitacaoReservaForm(data={
            'espaco': self.espaco.id,
            'data': self.data_reserva.isoformat(),
            'hora_inicio': inicio,
            'hora_fim': fim,
        })

    def test_impede_reserva_sobreposta(self):
        formulario = self.criar_formulario('15:00', '17:00')

        self.assertFalse(formulario.is_valid())
        self.assertIn(
            'Este espaço já possui uma reserva',
            str(formulario.errors)
        )

    def test_permite_horarios_consecutivos(self):
        formulario = self.criar_formulario('16:00', '18:00')

        self.assertTrue(formulario.is_valid())

    def test_permite_horario_de_reserva_cancelada(self):
        Reserva.objects.filter(
            espaco=self.espaco
        ).update(status=Reserva.Status.CANCELADA)

        formulario = self.criar_formulario('14:00', '16:00')

        self.assertTrue(formulario.is_valid())

    def test_impede_data_passada(self):
        formulario = SolicitacaoReservaForm(data={
            'espaco': self.espaco.id,
            'data': (date.today() - timedelta(days=1)).isoformat(),
            'hora_inicio': '10:00',
            'hora_fim': '12:00',
        })

        self.assertFalse(formulario.is_valid())
        self.assertIn(
            'Não é possível reservar uma data passada.',
            str(formulario.errors)
        )

    def test_impede_horario_final_anterior(self):
        formulario = self.criar_formulario('16:00', '14:00')

        self.assertFalse(formulario.is_valid())
        self.assertIn(
            'O horário de término deve ser posterior ao início.',
            str(formulario.errors)
        )

    def test_impede_horarios_iguais(self):
        formulario = self.criar_formulario('14:00', '14:00')

        self.assertFalse(formulario.is_valid())
        self.assertIn(
            'O horário de término deve ser posterior ao início.',
            str(formulario.errors)
        )

    def test_usuario_autenticado_consegue_solicitar_reserva(self):
        self.client.force_login(self.usuario)

        resposta = self.client.post(
            '/reservas/solicitar/',
            data={
                'espaco': self.espaco.id,
                'data': self.data_reserva.isoformat(),
                'hora_inicio': '10:00',
                'hora_fim': '12:00',
            }
        )

        self.assertEqual(resposta.status_code, 302)

        reserva = Reserva.objects.get(
            espaco=self.espaco,
            data=self.data_reserva,
            hora_inicio=time(10, 0),
        )

        self.assertEqual(reserva.usuario, self.usuario)
        self.assertEqual(reserva.status, Reserva.Status.PENDENTE)

    def test_usuario_nao_autenticado_nao_pode_solicitar_reserva(self):
        resposta = self.client.get('/reservas/solicitar/')

        self.assertEqual(resposta.status_code, 302)
        self.assertIn('/login/', resposta.url)


class AnaliseECancelamentoTests(TestCase):

    def setUp(self):
        Usuario = get_user_model()
        self.admin = Usuario.objects.create_user(
            'admin_teste', password='senha_teste_123',
            perfil=Usuario.Perfil.ADMINISTRADOR,
        )
        self.aluno = Usuario.objects.create_user(
            'aluno_teste', password='senha_teste_123',
        )
        self.professor = Usuario.objects.create_user(
            'prof_teste', password='senha_teste_123',
            perfil=Usuario.Perfil.PROFESSOR,
        )
        self.espaco = Espaco.objects.create(
            nome='Sala 101', tipo='Sala', capacidade=40, localizacao='Bloco B'
        )
        self.data = date.today() + timedelta(days=3)

    def criar_reserva(self, usuario, inicio, fim, status=Reserva.Status.PENDENTE):
        return Reserva.objects.create(
            usuario=usuario, espaco=self.espaco, data=self.data,
            hora_inicio=inicio, hora_fim=fim, status=status,
        )

    def test_reserva_de_professor_entra_aprovada(self):
        reserva = self.criar_reserva(self.professor, time(8, 0), time(9, 0))
        self.assertEqual(reserva.status, Reserva.Status.APROVADA)

    def test_administrador_aprova_reserva(self):
        reserva = self.criar_reserva(self.aluno, time(10, 0), time(11, 0))
        self.client.force_login(self.admin)
        self.client.post(f'/reservas/{reserva.id}/aprovar/')
        reserva.refresh_from_db()
        self.assertEqual(reserva.status, Reserva.Status.APROVADA)
        notificacao = Notificacao.objects.get(usuario=self.aluno)
        self.assertIn('foi aprovada', notificacao.mensagem)
        self.assertFalse(notificacao.lida)

    def test_administrador_recusa_reserva(self):
        reserva = self.criar_reserva(self.aluno, time(10, 0), time(11, 0))
        self.client.force_login(self.admin)
        self.client.post(f'/reservas/{reserva.id}/recusar/')
        reserva.refresh_from_db()
        self.assertEqual(reserva.status, Reserva.Status.RECUSADA)
        notificacao = Notificacao.objects.get(usuario=self.aluno)
        self.assertIn('foi recusada', notificacao.mensagem)

    def test_aluno_nao_analisa_reservas(self):
        reserva = self.criar_reserva(self.aluno, time(10, 0), time(11, 0))
        self.client.force_login(self.aluno)
        self.assertEqual(self.client.get('/reservas/pendentes/').status_code, 403)
        self.assertEqual(
            self.client.post(f'/reservas/{reserva.id}/aprovar/').status_code, 403
        )

    def test_usuario_cancela_propria_reserva(self):
        reserva = self.criar_reserva(self.aluno, time(10, 0), time(11, 0))
        self.client.force_login(self.aluno)
        self.client.post(f'/reservas/{reserva.id}/cancelar/')
        reserva.refresh_from_db()
        self.assertEqual(reserva.status, Reserva.Status.CANCELADA)
        notificacao = Notificacao.objects.get(usuario=self.aluno)
        self.assertIn('foi cancelada', notificacao.mensagem)

    def test_nao_cancela_reserva_recusada(self):
        reserva = self.criar_reserva(
            self.aluno, time(10, 0), time(11, 0), Reserva.Status.RECUSADA
        )
        self.client.force_login(self.aluno)
        self.client.post(f'/reservas/{reserva.id}/cancelar/')
        reserva.refresh_from_db()
        self.assertEqual(reserva.status, Reserva.Status.RECUSADA)
        self.assertFalse(Notificacao.objects.exists())

    def test_nao_cancela_reserva_de_outro_usuario(self):
        reserva = self.criar_reserva(self.professor, time(10, 0), time(11, 0))
        self.client.force_login(self.aluno)
        resposta = self.client.post(f'/reservas/{reserva.id}/cancelar/')
        self.assertEqual(resposta.status_code, 404)


class BloqueioHorarioTests(TestCase):
    """Horários bloqueados por administradores e destaque no calendário."""

    def setUp(self):
        Usuario = get_user_model()
        self.admin = Usuario.objects.create_user(
            username='admin_teste', password='senha_teste_123',
            perfil='ADMINISTRADOR',
        )
        self.aluno = Usuario.objects.create_user(
            username='aluno_calendario', password='senha_teste_123',
        )
        self.espaco = Espaco.objects.create(
            nome='Sala de Teste', tipo='Sala', capacidade=20,
            localizacao='Bloco B',
        )
        dia = date.today() + timedelta(days=14)
        self.segunda = dia - timedelta(days=dia.weekday())

    def bloquear(self, inicio=8, fim=12, data=None):
        return BloqueioHorario.objects.create(
            espaco=self.espaco, data=data or self.segunda,
            hora_inicio=time(inicio, 0), hora_fim=time(fim, 0),
            motivo='Manutenção dos computadores', criado_por=self.admin,
        )

    def reservar(self, status, inicio, fim, data=None):
        return Reserva.objects.create(
            usuario=self.aluno, espaco=self.espaco, data=data or self.segunda,
            hora_inicio=time(inicio, 0), hora_fim=time(fim, 0), status=status,
        )

    def calendario(self, semana=None):
        self.client.force_login(self.aluno)
        return self.client.get(
            reverse('reservas_do_espaco', args=[self.espaco.id]),
            {'semana': (semana or self.segunda).isoformat()},
        )

    # --- Regras de classificação -------------------------------------

    def test_regras_de_situacao(self):
        aprovada = Reserva(status=Reserva.Status.APROVADA)
        pendente = Reserva(status=Reserva.Status.PENDENTE)
        bloqueio = BloqueioHorario()

        self.assertEqual(situacao_do_horario([], []), 'livre')
        self.assertEqual(situacao_do_horario([pendente], []), 'pendente')
        self.assertEqual(situacao_do_horario([aprovada], []), 'ocupado')
        self.assertEqual(
            situacao_do_horario([pendente, aprovada], []), 'ocupado'
        )
        self.assertEqual(situacao_do_horario([aprovada], [bloqueio]), 'bloqueado')

    # --- Calendário ---------------------------------------------------

    def test_calendario_destaca_cada_situacao(self):
        self.bloquear(8, 10)
        self.reservar(Reserva.Status.APROVADA, 14, 15)
        self.reservar(Reserva.Status.PENDENTE, 16, 17)
        self.reservar(Reserva.Status.CANCELADA, 18, 19)

        resposta = self.calendario()
        cal = resposta.context['calendario']
        segunda = lambda hora: cal[hora]['celulas'][0]['situacao']

        self.assertEqual(segunda(8), 'bloqueado')
        self.assertEqual(segunda(9), 'bloqueado')
        self.assertEqual(segunda(10), 'livre')
        self.assertEqual(segunda(14), 'ocupado')
        self.assertEqual(segunda(16), 'pendente')
        self.assertEqual(segunda(18), 'livre')  # cancelada libera
        self.assertEqual(cal[8]['celulas'][1]['situacao'], 'livre')  # terça
        self.assertContains(resposta, 'Manutenção dos computadores')

    def test_horario_passado_nao_e_bloqueado(self):
        semana_passada = date.today() - timedelta(days=7)
        cal = self.calendario(semana_passada).context['calendario']

        celulas = [c for linha in cal for c in linha['celulas']]
        self.assertTrue(all(c['situacao'] == 'livre' for c in celulas))
        self.assertTrue(all(c['passado'] for c in celulas))

    # --- Reservas em horário bloqueado --------------------------------

    def test_nao_permite_reservar_horario_bloqueado(self):
        self.bloquear(8, 12)
        form = SolicitacaoReservaForm(data={
            'espaco': self.espaco.id, 'data': self.segunda.isoformat(),
            'hora_inicio': '11:00', 'hora_fim': '13:00',
        })

        self.assertFalse(form.is_valid())
        self.assertIn('bloqueado', str(form.errors))

    def test_permite_reservar_logo_apos_o_bloqueio(self):
        self.bloquear(8, 12)
        form = SolicitacaoReservaForm(data={
            'espaco': self.espaco.id, 'data': self.segunda.isoformat(),
            'hora_inicio': '12:00', 'hora_fim': '13:00',
        })

        self.assertTrue(form.is_valid(), form.errors)

    # --- Telas de bloqueio (somente administradores) -------------------

    def dados_bloqueio(self, **extra):
        dados = {
            'espaco': self.espaco.id, 'data': self.segunda.isoformat(),
            'hora_inicio': '08:00', 'hora_fim': '12:00',
            'motivo': 'Manutenção',
        }
        dados.update(extra)
        return dados

    def test_administrador_bloqueia_horario(self):
        self.client.force_login(self.admin)
        resposta = self.client.post(
            reverse('bloquear_horario'), self.dados_bloqueio()
        )

        self.assertRedirects(resposta, reverse('listar_bloqueios'))
        bloqueio = BloqueioHorario.objects.get()
        self.assertEqual(bloqueio.criado_por, self.admin)

    def test_aviso_quando_bloqueio_coincide_com_reserva(self):
        self.reservar(Reserva.Status.APROVADA, 9, 10)
        self.client.force_login(self.admin)
        resposta = self.client.post(
            reverse('bloquear_horario'), self.dados_bloqueio(), follow=True
        )

        self.assertContains(resposta, '1 reserva(s)')

    def test_nao_bloqueia_data_passada_nem_horario_invertido(self):
        ontem = (date.today() - timedelta(days=1)).isoformat()
        self.client.force_login(self.admin)

        self.client.post(reverse('bloquear_horario'), self.dados_bloqueio(data=ontem))
        self.client.post(
            reverse('bloquear_horario'),
            self.dados_bloqueio(hora_inicio='12:00', hora_fim='08:00'),
        )

        self.assertFalse(BloqueioHorario.objects.exists())

    def test_nao_permite_bloqueios_sobrepostos(self):
        self.bloquear(8, 12)
        self.client.force_login(self.admin)
        self.client.post(
            reverse('bloquear_horario'),
            self.dados_bloqueio(hora_inicio='11:00', hora_fim='14:00'),
        )

        self.assertEqual(BloqueioHorario.objects.count(), 1)

    def test_administrador_remove_bloqueio(self):
        bloqueio = self.bloquear()
        self.client.force_login(self.admin)
        self.client.post(reverse('remover_bloqueio', args=[bloqueio.id]))

        self.assertFalse(BloqueioHorario.objects.exists())

    def test_aluno_nao_gerencia_bloqueios(self):
        bloqueio = self.bloquear()
        self.client.force_login(self.aluno)

        self.assertEqual(
            self.client.get(reverse('listar_bloqueios')).status_code, 403
        )
        self.assertEqual(
            self.client.post(
                reverse('bloquear_horario'), self.dados_bloqueio()
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                reverse('remover_bloqueio', args=[bloqueio.id])
            ).status_code,
            403,
        )
        self.assertTrue(BloqueioHorario.objects.exists())


class CorrecoesFinaisTests(TestCase):

    def setUp(self):
        Usuario = get_user_model()
        self.admin = Usuario.objects.create_user(
            'admin_teste', password='senha_teste_123',
            perfil=Usuario.Perfil.ADMINISTRADOR,
        )
        self.aluno = Usuario.objects.create_user(
            'aluno_teste', password='senha_teste_123',
        )
        self.outro = Usuario.objects.create_user(
            'outro_teste', password='senha_teste_123',
        )
        self.espaco = Espaco.objects.create(
            nome='Lab 2', tipo='Laboratório', capacidade=20, localizacao='Bloco C'
        )
        self.data = date.today() + timedelta(days=3)

    def test_marca_notificacao_como_lida(self):
        notificacao = Notificacao.objects.create(usuario=self.aluno, mensagem='Teste')
        self.client.force_login(self.aluno)
        self.client.post(reverse('marcar_notificacao_lida', args=[notificacao.id]))
        notificacao.refresh_from_db()
        self.assertTrue(notificacao.lida)
        resposta = self.client.get(reverse('inicio'))
        self.assertEqual(resposta.context['quantidade_notificacoes'], 0)

    def test_marca_todas_notificacoes_como_lidas(self):
        for i in range(3):
            Notificacao.objects.create(usuario=self.aluno, mensagem=f'Teste {i}')
        self.client.force_login(self.aluno)
        self.client.post(reverse('marcar_todas_notificacoes_lidas'))
        self.assertFalse(Notificacao.objects.filter(lida=False).exists())

    def test_nao_marca_notificacao_de_outro_usuario(self):
        notificacao = Notificacao.objects.create(usuario=self.outro, mensagem='Teste')
        self.client.force_login(self.aluno)
        self.client.post(reverse('marcar_notificacao_lida', args=[notificacao.id]))
        notificacao.refresh_from_db()
        self.assertFalse(notificacao.lida)

    def test_get_nao_marca_notificacao(self):
        notificacao = Notificacao.objects.create(usuario=self.aluno, mensagem='Teste')
        self.client.force_login(self.aluno)
        self.client.get(reverse('marcar_notificacao_lida', args=[notificacao.id]))
        notificacao.refresh_from_db()
        self.assertFalse(notificacao.lida)

    def test_nao_aprova_reserva_em_horario_bloqueado(self):
        reserva = Reserva.objects.create(
            usuario=self.aluno, espaco=self.espaco, data=self.data,
            hora_inicio=time(10, 0), hora_fim=time(11, 0),
        )
        BloqueioHorario.objects.create(
            espaco=self.espaco, data=self.data,
            hora_inicio=time(9, 30), hora_fim=time(12, 0), motivo='Evento',
        )
        self.client.force_login(self.admin)
        self.client.post(reverse('aprovar_reserva', args=[reserva.id]))
        reserva.refresh_from_db()
        self.assertEqual(reserva.status, Reserva.Status.PENDENTE)
        self.assertFalse(Notificacao.objects.exists())

    def test_nao_aprova_reserva_que_ja_passou(self):
        reserva = Reserva.objects.create(
            usuario=self.aluno, espaco=self.espaco,
            data=date.today() - timedelta(days=1),
            hora_inicio=time(10, 0), hora_fim=time(11, 0),
        )
        self.client.force_login(self.admin)
        self.client.post(reverse('aprovar_reserva', args=[reserva.id]))
        reserva.refresh_from_db()
        self.assertEqual(reserva.status, Reserva.Status.PENDENTE)

    def test_nao_reserva_horario_de_hoje_que_ja_passou(self):
        from unittest import mock
        from datetime import datetime
        from django.utils import timezone

        agora = timezone.make_aware(datetime.combine(self.data, time(15, 0)))
        with mock.patch('reservas.forms.timezone.localtime', return_value=agora):
            passado = SolicitacaoReservaForm(data={
                'espaco': self.espaco.id, 'data': self.data,
                'hora_inicio': '14:00', 'hora_fim': '16:00',
            })
            futuro = SolicitacaoReservaForm(data={
                'espaco': self.espaco.id, 'data': self.data,
                'hora_inicio': '16:00', 'hora_fim': '17:00',
            })
            self.assertFalse(passado.is_valid())
            self.assertIn('hora_inicio', passado.errors)
            self.assertTrue(futuro.is_valid())
