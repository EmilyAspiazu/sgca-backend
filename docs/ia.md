# Anexo: uso de inteligencia artificial
Herramienta: ChatGPT. Interacción: elaboración inicial T02.03. Prompt literal del usuario: “Ayudeme realizando esta tarea” (acompañado de la plantilla T02.03). Se confirmó Grupo 1 y se solicitó seleccionar el framework más fácil permitido. Respuesta obtenida: backend FastAPI, persistencia relacional, módulos, pruebas, guía e informe. Fragmento generado (app/controllers/api.py):
```python
@router.post('/movimientos',status_code=201,tags=['Ahorros y aportaciones'],responses={409:{'description':'Saldo insuficiente o regla de negocio'},404:{'description':'Cuenta no encontrada'}})
def movimiento(data:m.Movimiento,u=Depends(cajero)):return s.movimiento(data,u)
```
Revisión técnica asistida (78 palabras aprox.; debe confirmarla personalmente el estudiante): el fragmento delega la operación al servicio y valida el perfil y modelo de entrada. La primera versión tenía consultas directas al repositorio en otros controladores; se desplazaron a servicios para mantener la arquitectura. Se corrigió además la diferencia entre fecha UTC y local que dejaba vacío el reporte diario. Las pruebas confirmaron saldo insuficiente, permisos, rollback en reverso y reporte. Quedan pendientes PostgreSQL, pruebas de concurrencia y revisión de reglas de mora. Esta revisión no representa verificación independiente de los integrantes.
