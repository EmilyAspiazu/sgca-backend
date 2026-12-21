# T02.01 - Trazabilidad del backend con la SRS
Fuente: Grupo 1 (2026), Especificación de Requerimientos de Software (SRS) del SGCA, versión 1.0, 15/11/2026. Alcance: gestión web de caja de ahorros, sin banca móvil, transferencias interbancarias ni trámites tributarios electrónicos.

| ID | Requisito resumido | Evidencia/alcance de implementación |
|---|---|---|
| RF-01–02 | Alta, edición, desactivación de usuarios; perfiles | `/usuarios`, `/auth/login`, 403 por perfil, bloqueo; pruebas integración |
| RF-03–04 | Plan contable y parámetros | `/plan-cuentas`, `/parametros`; plan de ejemplo y parámetros configurables |
| RF-05–09 | Registro, cédula válida/única, búsqueda, dos cuentas y estados | `/socios`, `/socios/{id}/cuentas`, `/socios/{id}/estado`; prueba alta/búsqueda/duplicación |
| RF-10–15 | Tipos de aportes, depósitos, retiros, límites, comprobante | `/tipos-aporte`, `/movimientos`, `/movimientos/{id}/comprobante`; PDF con secuencia; operación y restricciones verificados |
| RF-16 | Servicio externo tres movimientos | `/cuentas/movimientos`, clave en Authorization, 400/401/404; prueba 3 movimientos y propiedad |
| RF-17–20 | Solicitud, elegibilidad, decisión, amortización | `/creditos`, `/creditos/{id}/decision`, `/creditos/{id}/amortizacion`; francés y alemán verificados |
| RF-21–23 | Desembolso, pago mora/interés/capital, mora diaria | `/creditos/{id}/entrega`, `/creditos/{id}/pagos`; pago verificado, mora requiere casos de frontera y validación contractual |
| RF-24–27 | Diario, asiento balanceado, reverso y cierre | `/caja/transacciones`, `/caja/transacciones/{id}/reverso`, `/caja/cierres`; pruebas de balance, reverso y cierre |
| RF-28–32 | Libro diario, ahorros, cartera, aportes y exportación | `/reportes/{tipo}` en JSON, PDF y XLSX; pruebas de formatos y reportes |
| RNF-01–04 | Hash, 5 intentos, 15 min, bitácora | PBKDF2, bloqueo, sesión y bitácora; prueba bloqueo/logout, expiración necesita prueba explícita |
| RNF-05–08 | TLS, rendimiento, disponibilidad, respaldo | Pendiente verificar/desplegar: protocolo local HTTP, carga real, monitoreo y programación diaria |
| RNF-09 | Exactitud half-up | Centavos enteros y Decimal/half-up; prueba de redondeo |
| RNF-10–11 | Usabilidad y protección de datos | Pendiente pruebas con usuarios, revisión legal y controles de acceso de producción |
| RNF-12 | Mantenibilidad | Arquitectura por capas, módulos definidos, README y pruebas |
| RI-01–04 | Interfaz web/español, validación, impresión | Swagger y PDF; frontend e impresoras físicas pendientes |

No se afirma cumplimiento completo de requisitos no funcionales ni validación de todos los escenarios de negocio. Consultar SRS original para criterios detallados y SDD para decisiones DA-01 a DA-03.
