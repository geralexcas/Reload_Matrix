# SPEC-001 · Tareas de implementación

[Plan](SPEC-001-plan.md) · [Especificación y casos de aceptación](SPEC-001-control-auditoria-contable.md)

**Estado actual** 38 de 40 completadas. Cada casilla requiere revisión, prueba o evidencia reproducible y registro del resultado. Los identificadores entre paréntesis son dependencias directas. Los casos PA conservan la numeración de la especificación.

## Fase 1 · Diagnóstico y preparación

[Evidencia, requisitos de despliegue y pruebas de la fase 1](SPEC-001-fase-1.md)

- [x] **T01 · Calidad y contabilidad.** Preparar empresas sintéticas de comercio, servicios y taller con períodos, PUC, saldos iniciales equilibrados, medios de pago y dos terceros. Guardar saldos esperados por documento y empresa.
- [x] **T02 · Backend y calidad (T01).** Convertir los errores del diagnóstico en pruebas de caracterización. Registrar el fallo previo a cada corrección. Ampliar test_invoice_flow_via_api para comparar cantidades, costo, IVA y movimientos desde otra sesión.
- [x] **T03 · Contabilidad (T01).** Inventariar notas, pagos, referencias INV y WRN, aperturas, cuentas sin vínculo, períodos y políticas fiscales. Entregar consulta de diagnóstico de solo lectura y lista de orígenes ambiguos por empresa.
- [x] **T04 · Backend (T02, T03).** Implementar M1. Verificar varias aplicaciones por factura, importe reversible por línea, idempotencia y lectura del histórico sin vínculo. Probar migración con datos existentes.
- [x] **T05 · Backend (T03).** Implementar M2. Validar fechas de Bogotá, períodos faltantes, superpuestos o cerrados y versión de datos. Incorporar el control a las escrituras manuales, automáticas, aperturas, notas y reversiones.
- [x] **T06 · Seguridad (T04, T05).** Verificar aislamiento de M1 y M2 en ORM y RLS, claves entre entidades de la misma empresa y guardas del repositorio. Probar con usuario de aplicación sin privilegios elevados.
- [x] **T07 · Backend (T06).** Unificar transacciones, bloqueo ordenado, claves de idempotencia y registro de envíos externos pendientes. Inyectar fallos antes y después de flush. Verificar que un reintento no duplique movimientos o transmisiones.
- [x] **T08 · Backend y contabilidad (T07).** Centralizar cálculo Decimal, redondeo, validación de cuentas y partida doble. Rechazar cabeceras incoherentes, líneas con dos lados y monedas sin conversión aprobada.

## Fase 2 · Correcciones contables

[Evidencias y preparación del despliegue de la fase 2](SPEC-001-fase-2.md)

- [x] **T09 · Contabilidad y backend (T08).** Implementar RF-12 con vigencias, UVT 2026, régimen y responsabilidad de IVA independientes, retenciones y tratamiento de IVA de compras. Probar límites de vigencia y documentos históricos.
- [x] **T10 · Backend (T09).** Corregir creación de facturas con autoflush desactivado. Sincronizar líneas, separar borrador de causación y validar la cabecera. Verificar PA-02 sin efectos persistidos.
- [x] **T11 · Backend (T10).** Registrar costo histórico y salida por producto. Separar servicios. Verificar PA-01 con ingreso $100, IVA $19, costo $60, margen $40 y stock 9 antes de anular.
- [x] **T12 · Backend (T08).** Implementar aplicaciones parciales y mixtas, anticipos, cambio y billetera. Exigir cuenta de caja o banco autorizada y conciliar el pasivo por tercero. Validar insuficiencia de saldo y reintentos.
- [x] **T13 · Frontend (T10, T12).** Actualizar POSPaymentModal.vue, ventas y taller. Mostrar recibido, aplicado, cambio, saldo y estado devuelto por API. Verificar abono de $40 sobre $100 y rechazo de doble envío.
- [x] **T14 · Backend (T09, T12).** Corregir compras y egresos. Distinguir contado, crédito, tarjeta empresarial, gasto y activo. Verificar PA-06 con una sola salida y deuda cancelada. Sin cuenta válida no debe quedar pago.
- [x] **T15 · Backend y taller (T11, T12).** Integrar la orden con el cálculo común. Separar custodia, mano de obra, piezas, costos externos, garantías y anticipos. Probar facturación tras consumo previo sin segunda salida.
- [x] **T16 · Backend (T11, T14, T15).** Revertir efectos originales por identificador. Probar anulación repetida, recuperación parcial por serie, reembolso de proveedor, saldo a favor y cobro posterior. Completar PA-01 y PA-03 a PA-06.
- [x] **T17 · Backend (T16).** Confirmar persistencia de notas desde otra sesión. Verificar base e IVA por línea, tope reversible, borrador, rechazo y reintento. Ejecutar PA-08.
- [x] **T18 · Backend y contabilidad (T17).** Unificar cortes de diario, libros, IVA, balance y resultados. Excluir aperturas de compras, deduplicar orígenes y conciliar utilidad acumulada antes y después del traslado. Ejecutar PA-14.
- [x] **T19 · Backend y frontend (T18).** Retirar la estimación anual de renta de la ruta 350 y sustituirla por el auxiliar de retenciones. Actualizar etiquetas, contrato y consumidores. Verificar PA-09 y avisos de información incompleta.
- [x] **T20 · Calidad (T13, T19).** Ejecutar PA-01 a PA-09 y PA-14 en la versión integrada. Confirmar que el cierre existente rechaza escrituras en períodos bloqueados. Conservar comprobantes, diferencias y saldos finales por caso.
- [x] **T21 · Calidad y backend (T20).** Ejecutar en PostgreSQL la parte operativa de PA-10 con sesiones independientes. Simular dos cobros, doble anulación y fallo en cada paso. Verificar un único efecto y ausencia de residuos parciales.

## Fase 3 · Centro de control y auditoría contable

[Evidencias, permisos y verificación de la fase 3](SPEC-001-fase-3.md)

- [x] **T22 · Backend (T06).** Implementar M3 con ejecución, cobertura, resultado, caso, observaciones y acciones. Probar unicidad, historial, índices, migración y RLS en dos empresas.
- [x] **T23 · Backend (T22, T07).** Construir el motor de lectura consistente, comparación de versiones y cálculo firmado por dimensión. Probar dos diferencias opuestas sin compensación y una apertura ausente.
- [x] **T24 · Backend (T23, T16).** C01, C02 y C09. Conciliar cajas por turno, bancos y partidas pendientes, billeteras y anticipos. Diferenciar arqueo faltante, extracto pendiente y descuadre interno.
- [x] **T25 · Backend (T23, T16).** C03 y C04. Conciliar clientes y proveedores por tercero y documento. Detectar pagados con saldo y excluir abonos posteriores al corte.
- [x] **T26 · Backend (T23, T16).** C05 y C10. Comparar kardex valorizado, series, costos y órdenes. Probar doble recuperación y orden abierta. En comercio sin taller mostrar no aplicable con motivo.
- [x] **T27 · Backend (T23, T19).** C06 y C11. Comparar IVA y retenciones con libros y mayor por tarifa, tercero, concepto y fecha. Mostrar una regla ausente como cobertura incompleta.
- [x] **T28 · Backend (T23, T18).** C07, C08 y C12. Detectar asientos faltantes, duplicados, fuera de período y reversiones incompletas. Probar un balance cuadrado con auxiliares incorrectos.
- [x] **T29 · Backend (T24, T25, T26, T27, T28).** Implementar ciclo de hallazgos, asignación, evidencia, comprobación y reapertura. Probar vencimiento de justificación, separación de aprobador y prohibición de dispensar críticos.
- [x] **T30 · Backend y operaciones (T29).** Integrar APScheduler en core/scheduler.py a las 02:00 de Bogotá para el día anterior. Probar dos procesos, reinicio, fallo de una empresa, reintento y aislamiento de contexto.
- [x] **T31 · Backend y seguridad (T29).** Publicar API RF-18 de ejecuciones, hallazgos, acciones y CSV. Registrar permisos y AuditLog. Verificar paginación, filtros, códigos de error, exportación segura y acceso directo sin permisos.
- [x] **T32 · Frontend (T31).** Agregar vista en frontend/src/views/Accounting, ruta, SidebarNav, módulo Vuex, servicios y traducciones es/en. Mostrar período, última ejecución, cobertura, vigencia y estados vacíos o fallidos.
- [x] **T33 · Frontend (T32).** Completar filtros, detalle de cálculo, enlaces a soportes, cronología, asignación, comprobación y CSV. Cambiar de empresa con una respuesta anterior pendiente y comprobar que se descarta.
- [x] **T34 · Backend y frontend (T30, T33, T21).** Implementar simulación y endpoint de cierre RF-18. Validar revisión bajo bloqueo, persistir evidencia y mostrar obstáculos. Probar movimiento simultáneo, doble cierre y ausencia de rutas alternativas.
- [x] **T35 · Calidad y seguridad (T34).** Ejecutar PA-10 a PA-13 completas. Conservar ejemplos conformes y discrepantes de los doce controles, casos caducados, fallos parciales, usuarios restringidos y acceso cruzado por URL o exportación.
- [x] **T36 · Calidad (T35).** Ejecutar la matriz completa del plan en SQLite y PostgreSQL, cobertura, guardas, lint, compilación y recorridos Vue. Publicar resultado por PA, versión, entorno, evidencia y defectos pendientes.

[Resultados de la matriz y evidencia T36 por caso de aceptación](SPEC-001-T36.md)

## Fase 4 · Conciliación y despliegue

- [x] **T37 · Operaciones (T36).** Ensayar migración, interrupción, recuperación y restauración en copia aislada. Comparar saldos y conteos antes y después. Documentar versión compatible y procedimiento de contingencia. [Evidencia T37](SPEC-001-T37.md).
- [x] **T38 · Contabilidad y operaciones (T37).** Ejecutar diagnóstico piloto por modalidad y comparar los doce controles con conciliaciones manuales. Separar diferencias reales, datos insuficientes y errores de regla. [Evidencia T38](SPEC-001-T38.md).
- [ ] **T39 · Contabilidad (T38).** Revisar casos históricos con soporte y autorización por empresa. Registrar ajustes permitidos en período abierto, volver a ejecutar y archivar evidencia. Mantener pendientes los casos sin respaldo.
- [ ] **T40 · Responsable contable y operaciones (T39).** Entregar guía, matriz fiscal aprobada y acta de conformidad por empresa. Activar informes definitivos y bloqueo obligatorio solo con cobertura vigente y sin críticos pendientes. Verificar el primer ciclo diario y cierre supervisado.

## Trazabilidad para revisión

| Requisitos | Implementación principal | Aceptación |
|---|---|---|
| RF-01 a RF-04 | T04–T08 | PA-02, PA-07, PA-10 |
| RF-05 y RF-06 | T10–T13 | PA-01, PA-02, PA-04, PA-05 |
| RF-07 a RF-09 | T14–T16 | PA-03 a PA-06 |
| RF-10 y RF-11 | T17–T18 | PA-07, PA-08, PA-14 |
| RF-12 | T09, T19 | PA-09 |
| RF-13 | T32–T33 | PA-11, PA-13 y recorrido Vue |
| RF-14 | T23–T28 | PA-11 |
| RF-15 | T29–T30, T34 | PA-10, PA-12 |
| RF-16 y RF-17 | T04–T06, T22, T31 | PA-12, PA-13 |
| RF-18 | T31, T34 | PA-12, PA-13 y pruebas de contrato |

Al completar una tarea, actualizar la casilla y el contador inicial. Adjuntar a la revisión el identificador de tarea, cambios, evidencia, resultado y pendientes. Los ajustes históricos y la activación se registran por empresa, sin publicar datos de clientes en el repositorio.
