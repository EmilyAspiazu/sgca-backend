# Anexo: uso de inteligencia artificial
Herramienta: ChatGPT. Interacción: elaboración inicial T02.03. Prompt literal del usuario: “Ayudeme realizando esta tarea” (acompañado de la plantilla T02.03). Se confirmó Grupo 1 y se solicitó seleccionar el framework más fácil permitido. Respuesta obtenida: backend FastAPI, persistencia relacional, módulos, pruebas, guía e informe. Fragmento generado (app/controllers/api.py):
```python
@router.post('/movimientos',status_code=201,tags=['Ahorros y aportaciones'],responses={409:{'description':'Saldo insuficiente o regla de negocio'},404:{'description':'Cuenta no encontrada'}})
def movimiento(data:m.Movimiento,u=Depends(cajero)):return s.movimiento(data,u)
```
Revisión técnica asistida (78 palabras aprox.; debe confirmarla personalmente el estudiante): el fragmento delega la operación al servicio y valida el perfil y modelo de entrada. La primera versión tenía consultas directas al repositorio en otros controladores; se desplazaron a servicios para mantener la arquitectura. Se corrigió además la diferencia entre fecha UTC y local que dejaba vacío el reporte diario. Las pruebas confirmaron saldo insuficiente, permisos, rollback en reverso y reporte. Quedan pendientes PostgreSQL, pruebas de concurrencia y revisión de reglas de mora. Esta revisión no representa verificación independiente de los integrantes.

---

# T02.04: pruebas unitarias
Herramienta: Claude (Claude Opus 5.6, Anthropic). Prompt literal: “Lee esta tarea, ponte en contexto y te adjunto todo lo necesario para que sigas con lo que necesitas.” (con la plantilla T02.04, el informe T02.03 y el enlace del repositorio).

Alcance: aporte de Leonel Paredes. Respuesta: pruebas de `tests/unitarias`, `pytest.ini`, doctest en `core.py` y `scripts/cobertura_metodos.py`.

Para comprobar que las pruebas no fueran cobertura aparente se introdujeron 53 errores deliberados en el código. La primera versión de las pruebas unitarias dejó pasar 8. Se corrigieron 4 pruebas débiles; los otros 4 errores están en el SQL, que un repositorio simulado no ejecuta, y los detectan las pruebas de integración (para uno hubo que añadir un caso en `test_creditos.py`).
