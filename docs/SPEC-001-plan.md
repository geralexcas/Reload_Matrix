# SPEC-001 · Plan de implementación

[Especificación](SPEC-001-control-auditoria-contable.md) · [Tareas](SPEC-001-tareas.md) · [Diagnóstico](revision-contable-787df33.md)

**Reload_Matrix · Base 787df33 · Plan propuesto, sin cambios desplegados**

El primer resultado verificable será una venta cuyo comprobante, inventario, IVA, caja y margen coincidan. La entrega termina cuando el contador pueda identificar una diferencia, seguirla hasta el soporte, verificar su corrección y cerrar el período con evidencia vigente. El bloqueo de FiscalPeriod no genera un asiento de traslado del resultado.

## 1. Secuencia de entrega

| Fase | Trabajo y dependencias | Evidencia para avanzar |
|---|---|---|
| 1. Diagnóstico y preparación | T01–T08. Partir de datos sintéticos y una copia aislada autorizada. Introducir vínculos, períodos, seguridad y transacciones antes de cambiar los flujos. | Defectos reproducidos, migración ensayada, catálogo por empresa y listado de datos faltantes. Sin ajustes históricos. |
| 2. Correcciones | T09–T21. Estabilizar venta, costos y cobros antes de conectar compras, taller, notas y reportes. | PA-01 a PA-09 y parte transaccional de PA-10 y PA-14. Comparar saldos desde otra sesión después de cada confirmación o reversión. |
| 3. Centro de control | T22–T36. Ejecutar controles en modo diagnóstico, integrar API y Vue, validar cierre simulado. | C01–C12 con ejemplos conformes y discrepantes. PA-01 a PA-14 completas en el entorno adecuado, incluida concurrencia. |
| 4. Conciliación y despliegue | T37–T40. Empezar con empresas piloto de comercio, servicios y taller. | Diferencias explicadas, correcciones aprobadas, evidencia de restauración y autorización por empresa antes del bloqueo obligatorio. |

**Orden de trabajo.** Empezar por T01 y T02. Las dependencias de la lista de tareas indican cuándo se puede iniciar cada trabajo. La infraestructura de auditoría se puede preparar después de T05 y T06. Las comparaciones financieras deben usar contratos de contabilización ya estabilizados. Los rangos de fase agrupan entregables, sin exigir una única entrega de código.

**Responsabilidad propuesta.** Contabilidad valida políticas, saldos y excepciones. Backend implementa registros, controles y seguridad. Frontend implementa captura y consulta. Calidad conserva evidencia por caso. Operaciones ensaya despliegue y restauración. La aprobación de una advertencia corresponde a alguien distinto del solicitante.

## 2. Diseño de implementación

### Registro de operaciones

En backend/app/services, compartir las reglas entre invoicing_service, purchase_service, repair_service, treasury_service, wallet_service y accounting_service. Mantener los contratos actuales donde sean compatibles. Inventariar consumidores de estados, importes y reportes antes de modificar respuestas. Para pagos parciales y el antiguo formulario 350, entregar el cambio de API y sus consumidores juntos.

1. Verificar identidad, empresa y permisos. Validar versión de la solicitud, tercero, cuentas, moneda y fecha económica local. Reservar la clave de idempotencia en la misma transacción.
2. Bloquear período y recursos afectados en orden estable. Releer saldos disponibles, cantidades pendientes y reglas fiscales vigentes. Calcular importes con Decimal y contrastar cabecera y líneas.
3. Persistir el evento y asociar los renglones por relación o con flush y recarga explícita. Conservar autoflush desactivado. Aplicar una sola vez los movimientos físicos, monetarios y contables que correspondan al hecho económico.
4. Validar partida doble y exactitud entre documento y auxiliares. Confirmar desde el límite exterior o revertir todo. Guardar antes de confirmar las comunicaciones externas pendientes y despacharlas después, con reintento trazable.
5. Para anular, localizar cada efecto original y su saldo reversible. Una devolución física exige recepción efectiva. El reembolso exige salida o entrada real de fondos. Una diferencia pendiente conserva el derecho u obligación por tercero.

### Datos y migraciones

| Entrega Alembic propuesta | Datos y restricciones | Verificación |
|---|---|---|
| M1 · Eventos y pagos | Evento, origen y líneas, aplicación por documento y medio, referencia de reversión e historial de costo. Clave única por empresa, tipo y clave de petición, con huella del contenido. | Mismo reintento devuelve el original. Clave con otro contenido genera conflicto. Los registros antiguos siguen legibles. |
| M2 · Política y corte | Vigencias tributarias, evidencia de aprobación, versión de datos por empresa, vínculo con FiscalPeriod y marca de cierre. | Rechazar vigencias ambiguas. Un cambio posterior no altera un documento emitido. |
| M3 · Auditoría | Ejecución, resultado por control, hallazgo estable, observación por ejecución, acciones y vínculo de cierre. Índices por empresa, período, estado, control y origen. | Reejecutar conserva el historial. Impedir ejecución duplicada activa, permitir una nueva comprobación posterior. |

Reutilizar modelos existentes antes de añadir tablas. Registrar modelos en app/models/sql y alembic/env.py. Incluir company_id, restricciones de pertenencia, filtro ORM y políticas RLS desde cada migración. Actualizar también las tablas de prueba en backend/tests/conftest.py. Ensayar sobre esquema vacío y copia existente. Las asociaciones históricas dudosas quedan pendientes, sin inferirlas por texto o importe.

### Cálculo, concurrencia y cierre

- Separar las consultas de los controles de la escritura de hallazgos. Cada control devuelve dimensión, importe esperado, observado, diferencia, severidad, cobertura y referencias. Usar saldos de apertura verificados y movimientos hasta el corte. Agrupar en base de datos y paginar el detalle.
- Actualizar una revisión de datos dentro de cada transacción relevante, incluidas importaciones, ajustes retroactivos y cambios de parámetros. Como primera implementación, invalidar conservadoramente los análisis de la empresa ante cambios relevantes. Los comentarios y consultas no invalidan cifras.
- Leer fuentes y revisión en una misma instantánea consistente de PostgreSQL. Comparar la revisión al terminar. Una ejecución obsoleta o parcial conserva evidencia, sin habilitar cierre ni resolver casos. Usar APScheduler existente, exclusión persistente entre procesos y recuperación de ejecuciones interrumpidas.
- Al cerrar, bloquear el período y la revisión en el mismo orden que los escritores. Volver a comprobar vigencia, cobertura y casos bloqueantes. Persistir actor, fecha y ejecución junto con is_closed. Si primero confirma un movimiento, exigir otra ejecución. Si primero cierra el contador, rechazar el movimiento.
- Exponer los contratos RF-18 mediante FastAPI. La vista Vue recibe cálculos ya resueltos, permite navegar al soporte y no modifica importes. Limpiar resultados y descartar respuestas tardías al cambiar de empresa.

## 3. Validación y despliegue

Desde backend, ejecutar en entornos de prueba separados. La suite crea y elimina tablas. TEST_DB=postgres requiere DATABASE_URL de una base de prueba desechable con rol sin privilegios de superusuario. Probar las migraciones reales por separado de las tablas creadas por las fixtures.

```bash
python scripts/check_tenant_guardrails.py
TEST_DB=sqlite pytest -q
TEST_DB=postgres pytest -q --cov=app --cov-report=term-missing --cov-fail-under=80
```

Desde frontend, usar npm ci, npm run lint -- --no-fix y npm run build según el repositorio. Sin suite Vue configurada en esta revisión, documentar recorridos de navegador, perfiles, resultado y evidencia. Registrar fallos previos por separado. No dar por probados bloqueos o RLS mediante SQLite.

**Activación por empresa.** Aplicar esquema aditivo, comprobar configuración, desplegar flujos corregidos y habilitar diagnóstico. Validar cierres simulados frente a conciliaciones manuales. Si faltan saldos de apertura, reglas o soportes, dejar el hallazgo visible. La aprobación debe incluir empresa, período, versión, responsable y fecha.

**Contingencia.** Ante duplicados, discrepancias nuevas o pérdida de aislamiento, suspender el flujo afectado y el cierre. Detener tareas programadas si agravan el incidente. Preservar registros y evidencia. Volver solo a una versión compatible con los datos escritos. Si no es compatible, mantener el flujo suspendido y corregir hacia adelante. Ensayar recuperación en copia aislada y conciliar de nuevo antes de reactivar. Nunca eliminar asientos ni restaurar encima de movimientos válidos para ocultar una diferencia.
