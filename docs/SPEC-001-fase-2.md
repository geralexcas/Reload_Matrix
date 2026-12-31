# SPEC-001 · Evidencia de la fase 2

[Lista de tareas](SPEC-001-tareas.md) · [Plan](SPEC-001-plan.md) · [Evidencia de fase 1](SPEC-001-fase-1.md)

| Tareas | Evidencia |
|---|---|
| T09 | La vigencia de IVA cambia a las 05:00 UTC del día colombiano de inicio. SIMPLE admite responsabilidad independiente. La compra conserva el IVA facturado y capitaliza la parte no descontable. La retención usa el concepto, tercero, tarifa y UVT vigentes. |
| T10–T11 | Se prueba el borrador sin movimiento, su publicación con el mismo identificador y el rechazo de cabeceras inconsistentes. La venta de 119 registra ingreso 100, IVA 19, costo 60 y existencia 9 desde 10. |
| T12–T13 | El cobro mixto aplica billetera y banco. Un cobro posterior admite efectivo, cambio y anticipo explícito. Vue muestra recibido, aplicado, cambio y saldo y envía una clave de reintento. |
| T14 | Compra financiada y pago contra proveedores. La compra de contado reduce caja una vez. La tarjeta empresarial afecta el pasivo. Se rechaza el egreso sin cuenta. |
| T15–T16 | Una orden puede registrar consumo previo, facturar sin repetir la salida e identificar mano de obra, servicio externo y garantía. Anular invierte los asientos vinculados y recupera existencias cuando se confirma la devolución física. La prueba sin reembolso conserva el efectivo y registra saldo a favor. |
| T17 | La nota persiste entre peticiones, admite reintento y conserva base y tarifa de cada línea. Una nota de 105 sobre la línea al 5 % reduce ese IVA en 5. La tarifa al 19 % conserva su importe. |
| T18–T19 | El corte colombiano separa enero de febrero y excluye cobros de marzo del saldo anterior. El resultado se incorpora una vez al patrimonio. La ruta 350 devuelve un auxiliar de retenciones con estado de revisión e identifica documentos incompletos. |
| T20 | Las pruebas antes marcadas como fallos esperados pasan con las correcciones. Se conserva cobertura de cierres, reversión, procedencia del IVA y conciliación por documento. |
| T21 | En PostgreSQL 16 migrado y con rol restringido, dos sesiones compiten por el último saldo. Un cobro se rechaza. Dos solicitudes de anulación producen un solo reembolso y una sola devolución. Los fallos inyectados después de mover inventario, publicar asiento y cobrar revierten los efectos. |

## Preparación para despliegue

- Las revisiones de Alembic ac0011000003 y ac0011000004 agregan los vínculos de operación, el estado PARTIAL y la columna de ensamblaje donde falta. Ejecutarlas primero sobre una copia y verificar permisos del rol. Los datos de prueba se generaron en SQLite y PostgreSQL temporal. La migración de producción queda a cargo del proceso de despliegue.
- Los documentos históricos sin vínculos completos permanecen consultables. Los cobros y reversiones sobre esos documentos requieren conciliar sus orígenes. Los estados y saldos nuevos dependen de la política fiscal vigente aprobada por empresa.
- La configuración vigente debe indicar el responsable de IVA para SIMPLE y demás casos ambiguos. Las reglas de retención requieren tercero, concepto, cuenta y fuente aprobada. Se verificó la UVT 2026 con la [Resolución DIAN 000238 de 2025](https://normograma.dian.gov.co/dian/compilacion/docs/resolucion_dian_0238_2025.htm).
- La ruta nueva de auxiliar interno es /api/v1/accounting/retenciones/auxiliar/. La antigua ruta 350 permanece como alias de compatibilidad. El auxiliar es un borrador para revisión, con estado INCOMPLETO donde falte evidencia.
- El flujo de notas registra una respuesta con evidencia suministrada por un operador. Las pruebas usan datos simulados. La transmisión real y la validación del documento electrónico requieren el proveedor autorizado configurado.
- El Centro de control y el bloqueo de cierre basado en sus hallazgos corresponden a la fase 3. Se mantiene la validación de períodos de la fase 1.

## Resultado verificado

La suite del backend en Reload_Matrix registró 211 pruebas aprobadas, 2 omitidas y ningún fallo. Incluye tres pruebas contra PostgreSQL 16 temporal. Las dos omitidas requieren la configuración especial de la prueba anterior de doble cobro o la ejecución de toda la suite con TEST_DB=postgres. La compilación de Vue y las guardas de aislamiento pasaron. También se aplicaron ambas migraciones en una copia PostgreSQL con un asiento histórico y se corroboró su conservación.
