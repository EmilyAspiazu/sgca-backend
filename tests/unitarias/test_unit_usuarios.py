"""Pruebas unitarias de usuarios, contraseñas, inicio de sesión, caducidad y permisos."""
from datetime import datetime, timedelta
from unittest.mock import Mock, patch
from zoneinfo import ZoneInfo

import pytest

from app.controllers import api
from app.models import schemas as m
from app.services import core

CEDULA = '1710034065'      # cédula de ejemplo con dígito verificador correcto
MOMENTO = datetime(2026, 6, 15, 10, 0, tzinfo=ZoneInfo('America/Guayaquil'))


@pytest.mark.parametrize('cedula', [
    '1710034064',      # dígito verificador incorrecto
    '171003406',       # nueve dígitos
    '17100340655',     # once dígitos
    '17100A4065',      # letra
    '2510034065',      # provincia inexistente, verificador correcto
    '0010034064',      # provincia cero, verificador correcto
    '1760034064',      # tercer dígito 6 con verificador correcto: no es persona natural
])
def test_validate_cedula_rechaza(cedula, rechaza):
    with rechaza(400, 'Cédula inválida'):
        core.validate_cedula(cedula)


def test_validate_cedula_acepta_valida():
    core.validate_cedula(CEDULA)


@pytest.mark.parametrize('correo', ['sinarroba.com', 'a@sinpunto', 'con espacio@x.com'])
def test_email_rechaza_formatos_invalidos(correo, rechaza):
    with rechaza(400, 'Correo'):
        core.email(correo)


def test_password_hash_usa_sal_y_solo_valida_la_clave_correcta():
    a, b = core.password_hash('ClaveSegura1'), core.password_hash('ClaveSegura1')
    assert a != b and 'ClaveSegura1' not in a
    assert core.password_ok('ClaveSegura1', a)
    assert not core.password_ok('claveSegura1', a)


# --- login -------------------------------------------------------------------
@pytest.fixture
def cajero(repo, monkeypatch):
    monkeypatch.setattr(core, 'password_ok', lambda clave, _: clave == 'correcta')
    fila = repo.fila('usuarios', id='u1', username='caja', password='h', rol='Cajero', activo=1, fallos=0)
    repo.one('FROM usuarios', fila)
    return fila


def test_login_correcto_reinicia_fallos_y_guarda_token_cifrado(repo, cajero):
    cajero['fallos'] = 4
    r = core.login(m.Login(username='caja', password='correcta'))
    assert r['rol'] == 'Cajero'
    assert repo.actualizados('usuarios') == [{'fallos': 0}]
    sesion, = repo.insertados('sesiones')
    assert sesion['token'] == core.digest(r['access_token']) != r['access_token']


def test_login_incorrecto_suma_un_fallo(repo, cajero, rechaza):
    cajero['fallos'] = 2
    with rechaza(401, 'Credenciales'):
        core.login(m.Login(username='caja', password='mala'))
    assert repo.actualizados('usuarios') == [{'fallos': 3}]
    assert repo.insertados('sesiones') == []


@pytest.mark.parametrize('cambios', [{'fallos': 5}, {'activo': 0}])
def test_login_bloqueado_aunque_la_clave_sea_correcta(repo, cajero, rechaza, cambios):
    cajero.update(cambios)
    with rechaza(401, 'bloqueada'):
        core.login(m.Login(username='caja', password='correcta'))
    assert repo.insertados('sesiones') == []


def test_login_usuario_inexistente_no_revela_el_motivo(repo, rechaza):
    with rechaza(401, 'Credenciales inválidas'):
        core.login(m.Login(username='nadie', password='x'))


# --- sesión ------------------------------------------------------------------
@pytest.fixture
def sesion(repo, cajero):
    def hace(**tiempo):
        repo.one('FROM sesiones', {'usuario_id': 'u1', 'ultima': (MOMENTO - timedelta(**tiempo)).isoformat()})
    reloj = Mock(wraps=datetime)
    reloj.now.side_effect = lambda tz=None: MOMENTO.astimezone(tz)
    with patch.object(core, 'datetime', reloj):
        yield hace


def test_auth_acepta_sesion_antes_de_15_minutos_y_la_renueva(repo, sesion):
    sesion(minutes=14, seconds=59)
    u = core.auth('token')
    assert u == {'id': 'u1', 'username': 'caja', 'rol': 'Cajero', 'activo': 1}     # sin password ni fallos
    sql, valores = repo.mock.execute.call_args.args
    assert sql.startswith('UPDATE sesiones') and valores[1] == core.digest('token')


def test_auth_expira_a_los_15_minutos_exactos(repo, sesion, rechaza):
    sesion(minutes=15)
    with rechaza(401, 'expirada'):
        core.auth('token')
    repo.mock.execute.assert_not_called()


def test_auth_rechaza_token_desconocido_y_usuario_desactivado(repo, cajero, sesion, rechaza):
    with rechaza(401, 'expirada'):
        core.auth('token')
    sesion(minutes=1)
    cajero['activo'] = 0
    with rechaza(401, 'no habilitado'):
        core.auth('token')


def test_logout_borra_solo_la_sesion_actual(repo):
    core.logout('token')
    repo.mock.execute.assert_called_once_with('DELETE FROM sesiones WHERE token=?', (core.digest('token'),))


def test_roles_permite_el_perfil_y_bloquea_los_demas(rechaza):
    with patch.object(core, 'auth', return_value={'rol': 'Cajero'}):
        assert api.roles('Cajero', 'Contador')('t') == {'rol': 'Cajero'}
        with rechaza(403, 'no autorizado'):
            api.roles('Administrador')('t')
    with rechaza(401, 'Token requerido'):
        api.token(None)


# --- alta y edición ----------------------------------------------------------
def nuevo():
    return m.Usuario(cedula=CEDULA, nombre='Ana Paz', correo='ana@ejemplo.test', username='ana', password='ClaveDemo123',
                     rol='Cajero')


def test_create_user_guarda_la_clave_con_hash(repo, usuario):
    repo.one('SELECT * FROM usuarios WHERE id', {'id': 'n', 'username': 'ana', 'password': 'h', 'fallos': 0})
    assert core.create_user(nuevo(), usuario) == {'id': 'n', 'username': 'ana'}
    guardado, = repo.insertados('usuarios')
    assert core.password_ok('ClaveDemo123', guardado['password'])
    assert (guardado['activo'], guardado['fallos'], guardado['rol']) == (1, 0, 'Cajero')


def test_create_user_duplicado(repo, usuario, rechaza):
    repo.one('SELECT id FROM usuarios WHERE cedula', {'id': 'otro'})
    with rechaza(409, 'duplicado'):
        core.create_user(nuevo(), usuario)
    assert repo.insertados('usuarios') == []


def test_edit_user_reactivar_desbloquea_y_audita_sin_clave(repo, cajero, usuario):
    cajero.update(activo=0, fallos=5)
    core.edit_user('u1', m.UsuarioEdit(activo=True), usuario)
    assert repo.actualizados('usuarios') == [{'activo': 1, 'fallos': 0}]
    assert 'password' not in repo.insertados('bitacora')[0]['anterior']


def test_edit_user_guarda_la_nueva_clave_con_hash_y_desbloquea(repo, cajero, usuario, monkeypatch):
    monkeypatch.setattr(core, 'password_hash', lambda clave: f'hash-de-{len(clave)}')
    core.edit_user('u1', m.UsuarioEdit(password='OtraClave123'), usuario)
    cambio, = repo.actualizados('usuarios')
    assert cambio == {'password': 'hash-de-12', 'fallos': 0}


def test_edit_user_sin_cambios_no_escribe(repo, cajero, usuario):
    core.edit_user('u1', m.UsuarioEdit(), usuario)
    repo.mock.update.assert_not_called()
    repo.mock.insert.assert_not_called()


def test_edit_user_inexistente(repo, usuario, rechaza):
    with rechaza(404):
        core.edit_user('zz', m.UsuarioEdit(nombre='Nadie'), usuario)


def test_list_users_nunca_expone_clave_ni_fallos(repo):
    repo.all('FROM usuarios', [{'id': 'u1', 'username': 'caja', 'password': 'h', 'fallos': 3}])
    assert core.list_users() == [{'id': 'u1', 'username': 'caja'}]


# --- arranque ----------------------------------------------------------------
@pytest.fixture
def sin_esquema(monkeypatch):
    monkeypatch.setattr(core, 'init_db', lambda: None)


def test_bootstrap_exige_clave_de_administrador_segura(repo, sin_esquema, monkeypatch):
    monkeypatch.setenv('ADMIN_PASSWORD', 'corta')
    with pytest.raises(RuntimeError, match='ADMIN_PASSWORD'):
        core.bootstrap()
    assert repo.insertados('usuarios') == []


def test_bootstrap_crea_administrador_solo_la_primera_vez(repo, sin_esquema, monkeypatch):
    monkeypatch.setenv('ADMIN_PASSWORD', 'ClaveDemo123')
    core.bootstrap()
    admin, = repo.insertados('usuarios')
    assert admin['rol'] == 'Administrador' and core.password_ok('ClaveDemo123', admin['password'])
    repo.one('FROM usuarios LIMIT 1', {'id': admin['id']})
    core.bootstrap()
    assert len(repo.insertados('usuarios')) == 1


# --- consulta externa --------------------------------------------------------
@pytest.mark.parametrize('configurada, enviada', [('Clave1', 'Clave2'), ('', '')])
def test_consulta_externa_rechaza_clave_incorrecta_o_sin_configurar(monkeypatch, rechaza, configurada, enviada):
    monkeypatch.setenv('CONSULTA_API_KEY', configurada)
    with patch.object(core, 'consulta') as servicio, rechaza(401):
        api.consulta(CEDULA, 'AH-1', enviada)
    servicio.assert_not_called()
