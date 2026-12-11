from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from api.exceptions import DemandaValidationError
from api.server import app
from api.services import encaminhamento_implementacao as service
from api.services.session_service import SessionUser, cookie_name, create_token


REMETENTE = '10000000-0000-4000-8000-000000000001'
RESPONSAVEL = UUID('10000000-0000-4000-8000-000000000002')


@pytest.fixture
def envio(monkeypatch):
    rodada = {'codigo': 'H1', 'nome': 'Rodada A', 'status': 'homologada',
              'tipo_demanda_id': 3, 'ranking': [{'codigo': 'D1', 'demanda_id': REMETENTE}]}
    registro = {'id': RESPONSAVEL, 'demanda_codigo': 'D1', 'responsavel_nome': 'Responsável'}
    conn = Mock()
    conn.execute.side_effect = [
        Mock(fetchone=Mock(return_value={'nome': 'Demanda A'})),
        Mock(fetchone=Mock(return_value=registro)),
    ]

    @contextmanager
    def transacao():
        yield conn

    monkeypatch.setattr(service, 'atomic_connection', transacao)
    monkeypatch.setattr(service, '_pode_receber', lambda _: True)
    monkeypatch.setattr(service.sigma_usuario_repository, 'find_active_by_id', lambda _: {'username': 'Responsável'})
    monkeypatch.setattr(service.hierarquizacao_repository, 'get_by_codigo', Mock(return_value=rodada))
    monkeypatch.setattr(service, 'resultados_desatualizados', lambda _: False)
    monkeypatch.setattr(service, 'assinatura_resultados', lambda _: 'assinatura da síntese')
    dados = {'rodada_codigo': 'H1', 'demanda_codigo': 'D1', 'responsavel_id': RESPONSAVEL,
             'referencia_aval': 'Despacho 42', 'user': SimpleNamespace(id=REMETENTE, nome='Gestor')}
    return conn, rodada, registro, dados


def test_encaminhamento_vincula_aval_demanda_rodada_e_responsavel(envio):
    conn, _, registro, dados = envio
    assert service.enviar(**dados) == registro
    service.hierarquizacao_repository.get_by_codigo.assert_called_once_with('H1', for_update=True)
    insert, valores = conn.execute.call_args.args
    assert 'INSERT INTO demandas.encaminhamento_implementacao' in insert
    assert valores == ('D1', 'Demanda A', 'H1', 'Rodada A', 'assinatura da síntese',
                       'Despacho 42', RESPONSAVEL, 'Responsável', REMETENTE, 'Gestor')


def test_encaminhamento_exige_sintese_homologada(envio):
    conn, rodada, _, dados = envio
    rodada['status'] = 'calculada'
    with pytest.raises(DemandaValidationError, match='vigentes e homologados'):
        service.enviar(**dados)
    conn.execute.assert_not_called()


def test_apenas_gestor_pode_enviar(monkeypatch):
    operador = SessionUser(REMETENTE, '', 'operador', 'Operador', 'OPERADOR')
    enviar = Mock()
    monkeypatch.setattr(service, 'enviar', enviar)
    cliente = TestClient(app)
    cliente.cookies.set(cookie_name(), create_token(operador))
    resposta = cliente.post('/api/encaminhamentos', json={
        'rodada_codigo': 'H1', 'demanda_codigo': 'D1', 'responsavel_id': str(RESPONSAVEL),
        'referencia_aval': 'Despacho 42',
    })
    assert resposta.status_code == 403
    enviar.assert_not_called()
