# Plan de trabajo colaborativo, Grupo 1
Cada issue se registra en GitHub, asignado a su responsable, y se cierra mediante un Pull Request desde la rama indicada.

| Issue | Responsable | Tarea de revisión o mejora | Rama | Criterio de aceptación | Estado |
|---|---|---|---|---|---|
| #1 | Emily Aspiazu Potes | Revisar y ampliar validaciones de usuarios y socios | feature/usuarios-socios | Caso de datos inválidos, duplicados y roles | Completado (PR #6, `tests/test_emily.py`) |
| #2 | Emily Aspiazu Potes | Verificar depósitos, retiros, aportaciones y PDF; probar sesión 15 min | feature/ahorros | Saldo coherente, comprobante y errores documentados | Parcial (PR #6); falta prueba de sesión 15 min |
| #3 | Leonel Paredes | Revisar cuotas, amortización, pago parcial y mora | feature/creditos | Probar francés, alemán y atrasos | En revisión: rama `feature/creditos`, `tests/test_creditos.py` |
| #4 | Leonel Paredes | Validar contabilidad, reverso, cierre y exportación | feature/contabilidad-reportes | Asientos balanceados y reporte descargable | En revisión: rama `feature/contabilidad-reportes`, `tests/test_contabilidad.py` |
| #5 | Emily y Leonel | Configurar PostgreSQL, revisar juntos los PR, completar evidencia Swagger, matriz y declaración de IA | chore/verificacion | Ejecución real en Docker y contribuciones trazables | Swagger documentado en rama `chore/swagger-docs`; falta ejecución real en Docker y declaración de IA final |

Repositorio: https://github.com/EmilyAspiazu/sgca-backend. Cada integrante hace commits con su propia cuenta.

## T02.04: pruebas unitarias

| Responsable | Aporte | Rama |
|---|---|---|
| Emily Aspiazu Potes | Asientos contables (`test_asientos_contables.py`), doctest de redondeo (`test_redondeo_doctest.py`), configuración de cobertura y dependencias | `emily/pruebas-unitarias` (PR #11) |
| Leonel Paredes | `tests/unitarias`: créditos, contabilidad, reportes, usuarios, socios, ahorros y repositorio; `pytest.ini` y cobertura por método | `feature/pruebas-unitarias-creditos` |
