# Revisión de la apertura contable 2027 de Evocomputo

**Estado de trabajo** En revisión, sin asientos ni ajustes registrados. El corte previsto para los saldos es el 31 de diciembre de 2026 en hora de Bogotá. La fecha de apertura propuesta es el 1 de enero de 2027. La fecha del despliegue técnico puede ser posterior.

## Qué se pudo preparar ahora

- En el ensayo local anterior se verificó una apertura técnica sin productos, movimientos de inventario, cajas, cuentas bancarias, transacciones de tesorería ni asientos. El flujo actual utiliza una sola base con empresas separadas por su identificador interno.
- Se compararon los auxiliares con el mayor en una restauración desechable del respaldo autorizado del 30 de diciembre de 2026. La revisión se limitó a Evocomputo. La copia es anterior al corte de cierre.
- La hoja privada de revisión separa las cifras del respaldo, los saldos confirmados, las diferencias y las referencias a soportes. Se guarda fuera del repositorio junto a los respaldos autorizados.

## Evidencia que corresponde al cierre

| Rubro | Qué validar |
|---|---|
| Caja | Arqueo al cierre por caja, con responsable y diferencias explicadas. Conciliar con el auxiliar y la cuenta de mayor asociada. |
| Bancos | Extracto al corte por cuenta y moneda, depósitos en tránsito, transferencias, comisiones y demás partidas conciliatorias. Una diferencia o un mayor acreedor en el respaldo requiere investigación y soporte. |
| Inventario propio | Conteo por SKU, unidad y serie cuando aplique. Confirmar el costo con kardex, compras y soportes. Revisar servicios registrados como productos e inactivos con existencia. Conciliar la valoración de existencias propias con el mayor. |
| Equipos de clientes | Conciliar los equipos físicamente en custodia con las órdenes pendientes. Mantener el detalle para seguimiento de entregas y garantías. Separar esas unidades del inventario propio. |
| Otros saldos | Conciliar cartera, proveedores, anticipos, impuestos, obligaciones, activos fijos y patrimonio con el balance de prueba y sus auxiliares. |

## Orden de trabajo y despliegue

1. Antes del despliegue, preparar el conteo, arqueo y conciliaciones. Recoger los soportes al corte y resolver diferencias con el contador responsable. Las cifras del respaldo de revisión sirven para ubicar diferencias.
2. Confirmar el balance de prueba de cierre y aprobar los saldos y cuentas de apertura. Verificar que los auxiliares coincidan con el mayor y que los débitos y créditos de apertura cuadren.
3. Con el destino operativo ya desplegado y validado, comprobar el NIT, el período abierto, el PUC, las cuentas vinculadas y el respaldo de contingencia. Ensayar la carga en una copia aislada antes de cargar los importes aprobados una sola vez.
4. Si el despliegue ocurre después del 1 de enero, separar el balance de apertura de los documentos de 2027 ya registrados en el sistema de origen. Conciliar y trasladar el intervalo sin duplicar facturas, pagos, existencias ni asientos.
5. Después de una carga autorizada, volver a comparar mayor y auxiliares y repetir el Centro de Auditoría. Conservar soporte, aprobación y referencia del registro por cada partida.

Al ensayar la carga hay que revisar los efectos automáticos de Reload_Matrix. Crear una caja o banco vinculado con saldo inicial positivo puede producir su propio asiento. Crear productos con existencia y costo inicial puede registrar una compra o un asiento. El asistente de apertura existente se concentra en caja, bancos y capital. El balance aprobado debe incluir también las demás partidas con saldo. La ruta elegida debe dejar el auxiliar y el mayor conciliados sin volver a contabilizar los mismos importes.

La preparación de esta revisión no cierra T39. El registro autorizado y la reauditoría corresponden a la etapa de contabilización.
