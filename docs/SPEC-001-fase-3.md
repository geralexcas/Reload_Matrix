# SPEC-001 · Centro de control y auditoría contable

[Lista de tareas](SPEC-001-tareas.md) · [Plan](SPEC-001-plan.md)

La pantalla se encuentra en **Contabilidad → Centro de control y auditoría contable**. Permite ejecutar controles al corte, revisar la cobertura, filtrar hallazgos, asignar responsables, solicitar comprobaciones, exportar el resultado y simular el cierre. Los hallazgos conservan observaciones por ejecución.

## Operación

- La migración M3 tiene revisión `ac0011000005`. Crea las tablas de auditoría con aislamiento por empresa y los permisos `accounting_audit`. Asigne explícitamente a cada perfil las acciones necesarias de lectura, ejecución, gestión, justificación, exportación y cierre. Los permisos de soporte en los módulos de origen siguen siendo independientes.
- El horario inicial de auditoría es a las 02:00 de Bogotá para el día anterior. `ACCOUNTING_AUDIT_HOUR` permite configurar la hora. La cola se revisa cada cinco minutos. Las ejecuciones interrumpidas se recuperan tras 15 minutos. El procesamiento y el cierre comparten el bloqueo por empresa con las escrituras contables.
- La simulación muestra los obstáculos. El cierre exige el corte final del período, la versión vigente de datos, cobertura suficiente y ausencia de hallazgos críticos pendientes. Registrar el cierre no genera asiento ni modifica saldos.
- El arqueo físico por turno se identifica como advertencia sin fuente cuando Reload_Matrix carece de esa evidencia. Los extractos faltantes, las aperturas de inventario sin trazabilidad y la información fiscal incompleta quedan visibles. Use los procedimientos contables de origen para corregir diferencias.
- Las pruebas se ejecutaron en bases desechables. El despliegue y la conciliación histórica corresponden a la fase 4.

## Evidencia

| Tareas | Verificación |
|---|---|
| T22–T23 | Migración real M3 en PostgreSQL, esquemas con RLS, discrepancias opuestas, cobertura incompleta, instantánea y versión de datos. |
| T24–T28 | C01 a C12 integrados. Las pruebas incluyen cuentas en oposición, extracto, pagos por documento, arqueo ausente, apertura de inventario, consumo de taller, IVA, retenciones, billetera, asientos, balance y registros posteriores al cierre. |
| T29–T31 | Historial, deduplicación, verificación, reapertura, vencimiento y aprobación separada. Se comprobó recuperación de una ejecución antigua en curso, aislamiento de fallos, API, filtros, control de versión, permisos y CSV. |
| T32–T33 | Vue compiló. En Chrome con API simulada se verificaron ejecución, detalle, acción, exportación y cambio de empresa con respuesta pendiente. |
| T34–T35 | Se verificaron el cierre simulado y el bloqueo directo, la obsolescencia de evidencia, la separación entre empresas y la carrera entre cierre y registro, usando PostgreSQL temporal con un rol restringido. Se verificó la exportación con transacciones PostgreSQL y el manejo del cursor de servidor. |

## Validación T36

La matriz SQLite y PostgreSQL pasó con cobertura global superior al 80 % en ambos motores. Vue pasó lint, pruebas y compilación. Los resultados por caso, las correcciones y las limitaciones se registran en [Evidencia T36](SPEC-001-T36.md).
