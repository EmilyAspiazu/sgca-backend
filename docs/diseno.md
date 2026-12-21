# T02.02 - Diseño de software implementado
Fuente: Grupo 1 (2026), Descripción de Diseño de Software (SDD) del SGCA, versión 1.0, 28/11/2026.

## Arquitectura
Monolito modular y API REST. Controladores de FastAPI delegan a servicios; los modelos Pydantic validan contratos; Repo abstrae las operaciones SQL; PostgreSQL y SQLite conservan relaciones. El modelo físico incluye usuarios, sesiones, parámetros, socios, cuentas, tipos de aporte, movimientos, créditos, cuotas, plan, diario, detalles, pagos, cierres, bitácora y secuencias.

```mermaid
flowchart LR
    C[Swagger o cliente] --> A[Controllers]
    M[Modelos Pydantic] --> A
    A --> S[Services]
    S --> R[Repositories]
    R --> D[(BD relacional)]
```

DA-01: las transacciones de depósito, retiro, entrega, pago, reverso y asiento se ejecutan como una unidad. SQLite utiliza BEGIN IMMEDIATE y PostgreSQL bloqueos SELECT FOR UPDATE para entidades modificadas. Deben probarse concurrencia y consistencia del cierre con PostgreSQL. DA-02: autenticación y autorización por perfil, token externo, caducidad por inactividad, PBKDF2-HMAC-SHA256 (salt y 600 000 iteraciones), registro de errores controlados. TLS pendiente de infraestructura. DA-03: centavos BIGINT en persistencia para exactitud; Decimal half-up para amortización. Sustituye DECIMAL(18,2) físico de la SDD por decisión técnica documentada; cadenas al serializar dinero para evitar pérdida de precisión. Los estados de crédito son SOLICITADO, APROBADO, RECHAZADO, VIGENTE y CANCELADO; la mora se deriva de las cuotas vencidas.

## Depósito
1. Controlador valida token, rol Cajero y datos Pydantic.
2. Servicio bloquea cuenta y socio, valida estado y monto.
3. Repositorio guarda saldo, movimiento, diario, asiento y bitácora dentro de la misma transacción.
4. Confirma; si aparece excepción hace rollback. Se devuelve saldo actualizado y referencia.

## Despliegue y respaldo
Compose define PostgreSQL 17 y la API. Las variables sensibles se almacenan fuera de Git. Para respaldar manualmente desde PowerShell (pida autorización y proteja los datos):
```powershell
docker compose exec -T db pg_dump -U sgca -d sgca -Fc -f /tmp/sgca.backup
docker compose cp db:/tmp/sgca.backup ./sgca.backup
```
Programación diaria, cifrado, retención 30 días y prueba real de restauración siguen pendientes. El ambiente de desarrollo está en HTTP local y no es apto para publicación de datos reales. La interfaz web, monitoreo mensual, impresión térmica y prueba de carga quedan fuera de la verificación actual.
