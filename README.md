# SGCA - Sistema de Gestión de Caja de Ahorros

T02.03 · Ingeniería de Software · Universidad Politécnica Salesiana · Grupo 1
Integrantes: Emily Aspiazu Potes y Leonel Paredes.

Backend académico en FastAPI, con API REST documentada mediante Swagger/OpenAPI y persistencia relacional. Implementación de referencia para revisar y publicar; no utilizar con dinero ni datos personales reales. Las tasas, cuentas y valores iniciales son de demostración, pendientes de validar con la directiva y contador.

## 1. Ejecutar sin Docker (Windows PowerShell)
Abra la carpeta `sgca-backend` en VS Code y una terminal PowerShell:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
$env:ADMIN_PASSWORD = 'ClaveDemoAdmin2026'
$env:CONSULTA_API_KEY = 'ClaveConsultaSoloDemo2026'
python -m uvicorn app.main:app --reload --no-access-log
```

Si PowerShell bloquea la activación, use `.\.venv\Scripts\python.exe` en lugar de `python` en los comandos y omita Activate.ps1. Se crea `sgca.db`. Para una prueba limpia, detener el servidor y eliminar solo la base de demostración; no hacerlo con datos reales. La contraseña inicial solo se lee al crear la BD. No publicar las claves.

- Swagger: http://127.0.0.1:8000/docs
- OpenAPI: http://127.0.0.1:8000/openapi.json
- Salud: http://127.0.0.1:8000/health
- Login inicial: `admin` y la contraseña definida en ADMIN_PASSWORD.

## 2. PostgreSQL con Docker Desktop
Con Docker Desktop iniciado:

```powershell
Copy-Item .env.example .env
notepad .env
# Sustituir las tres claves de ejemplo; DB_PASSWORD solo letras/números para la URL.
docker compose up -d --build
docker compose logs api
```

Abrir Swagger en la misma dirección. Para detener: `docker compose down` (conserva base de datos). No usar `down -v` si quiere conservar datos. El código cuenta con adaptador PostgreSQL y SQL compatible; la ejecución automatizada validada en este entorno utilizó SQLite, no PostgreSQL/Docker.

## 3. Probar Swagger
1. Abrir `/docs`. Ejecutar `POST /api/v1/auth/login` con el usuario admin y copiar `access_token`.
2. Clic en **Authorize** y pegar solo el token (no escribir Bearer). Crear usuarios de tipo Cajero, Oficial de credito, Directivo y Contador mediante `POST /usuarios`. Usar cédulas sintéticas válidas; vea `tests/test_api.py`.
3. Iniciar sesión como Cajero, cambiar el token en Authorize y registrar un socio. Se devuelven las cuentas AH y AP. Registrar depósito por `POST /movimientos`, retirar una fracción y probar un retiro mayor al saldo (HTTP 409).
4. Como Oficial de credito crear crédito; como Directivo aprobarlo; como Cajero entregarlo. Consultar amortización y pagar cuota. Como Contador consultar libro diario y reversar.
5. Para la consulta externa, Authorize con CONSULTA_API_KEY y consultar `GET /cuentas/movimientos` indicando cédula y cuenta del socio. Devuelve saldo y hasta 3 movimientos.
6. Exporte reportes en PDF/XLSX. Pruebe que un perfil que no tiene autorización devuelve 403. No usar datos reales en las capturas.

Ejemplo de datos sintéticos para crear socio y usuarios: ejecutar desde la raíz `python -c "from tests.test_api import cedula; print([cedula(i) for i in range(1,6)])"` (la prueba completa genera todos los datos). La cédula sintética no representa un registro de una persona real y debe usarse solo en la demo.

## 4. Pruebas reproducibles
```powershell
python -m unittest discover -s tests -v
```
Las pruebas usan SQLite temporal y no tocan la BD del servidor. Resultados verificados en `docs/resultados-pruebas.txt`. Las pruebas cubren el flujo completo de integración, reglas unitarias, usuarios/socios/ahorros (`test_emily.py`), créditos (`test_creditos.py`), contabilidad y reportes (`test_contabilidad.py`) y documentación Swagger (`test_swagger.py`). Swagger publica 25 rutas y 31 operaciones, todas con resumen, descripción y respuestas de error. No se validó carga, disponibilidad mensual, despliegue HTTPS ni ejecución PostgreSQL en el entorno actual.


### Pruebas unitarias y cobertura (T02.04)
```powershell
python -m pip install -r requirements-dev.txt
# Solo unitarias
python -m pytest tests/unitarias tests/test_asientos_contables.py tests/test_redondeo_doctest.py app/services/core.py
python -m coverage run -m pytest                    # toda la suite, incluidos doctest e integración
python -m coverage report                           # falla si baja del 60 %
python -m coverage html                             # abrir htmlcov/index.html
python -m coverage json -q
python scripts/cobertura_metodos.py                 # porcentaje de métodos cubiertos
```
`tests/test_asientos_contables.py` y `tests/unitarias` aíslan cada servicio con `unittest.mock`. En `tests/unitarias`, `conftest.py` reemplaza el repositorio y fija la fecha. El SQL no se comprueba ahí, sino en las pruebas de integración de `tests/`.

## 5. Arquitectura
```
app/
  main.py                 # aplicación FastAPI y configuración
  models/schemas.py       # modelos de entrada y validación
  repositories/db.py      # conexión, esquema y operaciones SQL
  services/core.py        # negocio, autorización, contabilidad
  services/reports.py     # consultas de reportes y exportación
  controllers/api.py      # endpoints, autorización por perfil
```
`Cliente → Controlador → Servicio → Repositorio → BD`. El servicio abre la transacción; los cambios monetarios y asientos se confirman juntos o revierten. Internamente importes en centavos enteros (equivalentes exactos a dos decimales); interfaz devuelve cadenas decimales para precisión. Esto modifica la representación física DECIMAL(18,2) propuesta en SDD, no el valor monetario. Fechas de negocio en America/Guayaquil. Ver `docs/requerimientos.md`, `docs/diseno.md`, `docs/tareas.md`.

## 6. Publicar en GitHub (grupo)
1. Emily o Leonel crea un repositorio privado o público según la consigna, llamado `sgca-backend`, sin README inicial. En Settings → Collaborators invite al otro integrante. No incluir `.env`, base de datos ni datos sensibles.
2. Desde la carpeta extraída, ejecute (reemplace USUARIO con la cuenta propietaria):
```powershell
git init
git add .
git commit -m "Base SGCA: estructura y código asistido por IA"
git branch -M main
git remote add origin https://github.com/USUARIO/sgca-backend.git
git push -u origin main
```
Si Git solicita identidad, configure sus propios nombre y correo, sin suplantar a otro integrante. GitHub puede solicitar autenticación. No publique contraseñas.
3. Crear issues del archivo `docs/tareas.md` y asignarlos a los perfiles reales. Cada integrante debe revisar y mejorar las partes asignadas desde una rama y abrir un Pull Request. Ejemplo: `git checkout -b feature/validar-socios`, hacer una mejora real, probar, `git add .`, `git commit -m "Validar casos de socios"`, `git push -u origin feature/validar-socios`.
4. Revisar y fusionar PR; verificar que la pestaña Insights/Contributors y los issues documenten aportes reales. No basta con crear un único commit ni dividir artificialmente el código ya generado.
5. Copiar la URL real del repositorio al PDF T02.03; capturar la vista de Swagger local y el historial/Issues. Entregar PDF individualmente al AVAC. Con repositorio privado, verificar que el docente tenga acceso.

## Advertencias y pendientes
- Validar reglas de negocio, tasas reales, plan contable, cálculo contractual de mora, ajustes por pagos parciales y reversos antes de cualquier operación real. Se recomienda prueba de concurrencia específica para PostgreSQL (incluido cierre frente a transacciones simultáneas), migraciones, límites de consultas y revisión de auditoría.
- La API opera localmente por HTTP de demostración; configurar HTTPS (TLS 1.2+) y controlar acceso externo antes de exponerla. La clave externa es compartida para la demo; en producción usar credenciales individuales, alcance por socio y políticas de rotación.
- Respaldo automático, restauración, monitoreo de disponibilidad, carga y pruebas de usabilidad pendientes. Ejemplo de respaldo manual en `docs/diseno.md`. El frontend y las impresoras físicas no forman parte de este backend.
- Ver `docs/ia.md` para declaración de IA; Emily y Leonel deben revisar críticamente el código, confirmar el análisis y registrar su propio trabajo.
