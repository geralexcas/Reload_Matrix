# SPEC-001 · Correcciones contables y Centro de control y auditoría contable

**Proyecto** Reload_Matrix · **Estado** Propuesta para implementación · **Base** master 787df33
**Origen** [Revisión contable y tributaria](revision-contable-787df33.md). La numeración es local a docs. Las rutas de backend parten de backend/app.

## 1. Objetivo y límites

El contador debe poder seguir una venta, compra, reparación o pago desde el soporte hasta sus efectos en tesorería, auxiliares, inventario, mayor y reportes. Al seleccionar una diferencia debe conocer el importe, los documentos que la originaron, el responsable y la evidencia de su resolución.

Alcance obligatorio para comercio, servicios y talleres. Las reglas de taller solo se ejecutan donde el módulo aplique. El diagnóstico se habilita antes de exigir el bloqueo de cierre. El centro nunca modifica saldos, emite notas ni envía declaraciones. Quedan fuera la presentación tributaria, la reconstrucción automática de históricos y el cálculo completo de renta. El cierre previsto aquí bloquea el período de FiscalPeriod, sin generar por sí solo asientos de traslado de resultado.

## 2. Reglas comunes de registro

- **RF-01 · Unidad de trabajo.** Cada operación económica tendrá un identificador estable por empresa y tipo de evento. Guardar origen, documento y línea, tercero, fecha económica, instante de registro, moneda, importe, usuario, cuenta operativa, asiento y evento revertido según corresponda. Una factura puede tener muchos pagos. Una referencia de texto nunca será la única clave de reversión.
- **RF-02 · Integridad.** La operación exterior controla una transacción de PostgreSQL. Los servicios internos usan flush. Si falla un efecto obligatorio, revertir el conjunto, mostrar la causa y conservar el diagnóstico. Bloquear en orden estable período, documento, saldos y existencias afectados. Reintentar con la misma clave y datos devuelve el resultado original. Reutilizarla con otros datos devuelve conflicto. Las comunicaciones externas se procesan después de confirmar, con estado y reintento trazables.
- **RF-03 · Importes.** Calcular en servidor con Decimal, precisión suficiente para cantidades y costos, y redondeo monetario explícito a dos decimales COP por línea, respetando la política fiscal aplicable. Validar base, descuentos, tarifas, impuestos y cabecera antes de afectar saldos. Exigir débitos y créditos positivos en lados separados e igualdad exacta por asiento. Prohibir ajustes silenciosos. Validar cuentas habilitadas, tercero y pertenencia a la empresa. Separar monedas sin conversión autorizada.
- **RF-04 · Estados y fechas.** Separar borrador, causación, entrega, pago y estado DIAN. Un borrador sin otro hecho económico no contabiliza, cobra ni consume existencias. Registrar entregas o consumos previos como eventos propios. Usar fecha económica en America/Bogota y marcas técnicas UTC. Cada registro manual, automático, apertura, nota o reversión exige exactamente un período abierto aplicable. Si falta, se superpone o está cerrado, rechazar con explicación. Antes de activar la validación identificar empresas sin períodos y solicitar configuración. Nunca abrir períodos históricos por defecto.

## 3. Correcciones funcionales

| ID y prioridad | Comportamiento requerido | Servicios principales |
|---|---|---|
| RF-05 P0 | Asociar y sincronizar líneas antes de consultar la relación con autoflush desactivado. Unificar el cálculo de venta general y taller. Registrar ingreso neto, IVA por tarifa y costo histórico de salida contra inventario. Si falta configuración obligatoria, impedir la operación. Servicios sin consumo físico no mueven existencias. | invoicing_service, accounting_service, inventory_service |
| RF-06 P0 | El POS distinguirá importe recibido, cambio, pago aplicado, retención documentada y saldo. Admitir pagos parciales y mixtos en ventas y taller. El estado pagado exige saldo cero. Los excedentes son cambio o anticipo expresamente autorizado. Conciliar cada medio con su cuenta vinculada. La billetera aplicada reduce simultáneamente el auxiliar y el pasivo por anticipos. | invoicing_service, treasury_service, wallet_service, POSPaymentModal.vue |
| RF-07 P0 | Una compra a crédito causa proveedores. Cada abono debita proveedores y acredita la cuenta elegida. En contado registrar una sola salida y un único efecto contable. Distinguir tarjetas de crédito empresariales de transferencias. Rechazar pagos sin cuenta válida, saldo permitido o tercero correcto. No elegir la primera cuenta disponible. Una compra sin inventario debe imputarse al gasto, activo o concepto configurado. | purchase_service, treasury_service, accounting_service |
| RF-08 P0 | Revertir por identificadores los efectos de venta, compra u orden, incluidos pagos posteriores. Distinguir anulación documental, devolución física y reembolso. Si no se devuelve dinero, mantener saldo a favor o derecho de cobro identificado. Prohibir devolver más unidades o valor que el pendiente, duplicar entradas o dejar stock negativo. Las compras pagadas exigen contrapartida definida al recuperar fondos. | purchase_service, invoicing_service, repair_service |
| RF-09 P0 | La orden distingue repuesto, mano de obra, servicio externo, precio, costo, impuesto, descuento y cobertura por línea. Una sola salida por consumo y una entrada por recuperación efectiva, vinculadas a serie cuando proceda. Facturar no repite el consumo. Separar equipos en custodia del stock propio. Garantía propia reconoce el costo según política y evita ingresos ficticios. Identificar recuperación de fabricante y cortesía. Mantener anticipo y saldo por orden. | repair_service, inventory_service, accounting_service |
| RF-10 P0 | El diario conserva originales publicados y contrapartidas. Libro de ventas, compras, IVA, mayor, balance y resultados usan el mismo corte y eventos válidos. Excluir borradores sin causación. Una anulación posterior no borra el histórico del período original. Evitar descontar a la vez la factura y su nota. Integrar Purchase y facturas de compra sin duplicarlas. Separar saldos de apertura de compras del período. | accounting_service |
| RF-11 P0 | Persistir las notas en una transacción confirmada. Identificar factura, líneas afectadas, base, IVA de cada tarifa, motivo y estado. Separar efectos contables y fiscales por fecha de procedencia. Las notas borrador o rechazadas no rebajan automáticamente IVA. Conservar XML, respuesta y soporte cuando corresponda. | credit_debit_note_service, routers/invoicing, accounting_service |

### RF-12 · Configuración tributaria colombiana

1. Separar régimen de renta, responsabilidad de IVA, calidad de agente retenedor y características del tercero. Mantener vigencia, fuente y aprobador. Diferenciar operaciones gravadas, exentas, excluidas y no sujetas. Conservar el impuesto del proveedor y distribuir IVA descontable y mayor valor del costo o gasto conforme a la política aplicable. SIMPLE por sí solo no decide la tarifa.
2. Versionar UVT y reglas de retención por fecha, concepto, base, tarifa, tercero y condición del agente. Registrar retenciones practicadas y sufridas por separado. Para 2026 cargar $52.374 según [Resolución DIAN 000238 de 2025](https://normograma.dian.gov.co/dian/compilacion/docs/resolucion_dian_0238_2025.htm). Validar reglas al inicio y fin de vigencia, incluyendo cambios dentro de un año. No recalcular documentos antiguos con parámetros nuevos.
3. Retirar la estimación de renta de la ruta y etiquetas del [Formulario 350](https://muisca.dian.gov.co/WebFormReteFuente350v3/). Sustituirla por un auxiliar de retenciones del período conciliado con el mayor, separado por concepto y tercero. Marcar como borrador de revisión. Si falta información, indicar incompleto y bloquear su uso como resultado definitivo. La estimación anterior no se renombra como formulario 110.
4. El contador valida la matriz por empresa antes de habilitar informes definitivos. Conservar versión aplicada al documento. Referencia de revisión [Estatuto Tributario, artículos 437, 485, 488, 490, 908 y 915](https://normograma.dian.gov.co/dian/compilacion/docs/estatuto_tributario.htm).

## 4. Centro de control y auditoría contable

### RF-13 · Experiencia de uso

Añadir Contabilidad → Centro de control y auditoría contable en frontend/src/views/Accounting, con Vuex, traducciones es/en y permisos. Encabezado con empresa activa, período, corte, última ejecución exitosa, vigencia y botón Ejecutar controles. El cambio de empresa limpia filtros sensibles, caché y resultados anteriores.

- Resumen de controles conformes, críticos, advertencias, sin datos, no aplicables y fallidos. Distinguir datos desactualizados. Nunca representar error, ausencia de configuración o falta de permisos como conformidad. No sumar importes de distintos controles como una pérdida total.
- Tabla paginada con severidad, control, documento, fecha, tercero, cuenta, esperado, observado, diferencia, responsable y estado. Filtros por esos campos y módulo. Exportar CSV filtrado con corte, versión y moneda, bajo permiso y protección frente a fórmulas de hoja de cálculo.
- Al abrir un caso mostrar cálculo reproducible, enlaces a soporte, asiento y líneas, kardex, pagos, orden o nota, y cronología de acciones. Ejemplo de mensaje «Venta 125. Se facturó una unidad y no se registró la salida. Revise el movimiento de inventario antes de ajustar».
- Permitir asignar, comentar, adjuntar referencia a soporte y solicitar nueva comprobación. La corrección se hace en el flujo autorizado de origen. Sin botón para cuadrar automáticamente.

### RF-14 · Catálogo mínimo obligatorio

Para saldos comparar apertura conciliada más movimientos acumulados hasta el corte. Para flujos usar desde el inicio local inclusive hasta el día siguiente al corte exclusivo. Diferencia = observado menos esperado, con signo económico normalizado. Comparar por empresa, moneda y dimensión de la tabla, conservando detalle por evento. No compensar diferencias opuestas entre cuentas o documentos. Tolerancia monetaria inicial $0,00 tras redondeo y exactitud según unidad para cantidades.

| Control | Comparación y dimensión | Severidad |
|---|---|---|
| C01 Caja | Apertura + cobros + entradas − egresos − reembolsos frente a auxiliar y mayor por caja y turno. Mostrar aparte diferencia de arqueo físico. | Crítica |
| C02 Bancos | Auxiliar frente a mayor por banco. Comparar también con extracto ajustado por partidas conciliatorias identificadas. Sin extracto, marcar la conciliación externa pendiente. | Crítica interna, advertencia externa |
| C03 Clientes | Documentos financiados menos cobros, anticipos aplicados, retenciones y notas procedentes frente a cartera y mayor por tercero y documento. | Crítica |
| C04 Proveedores | Obligaciones netas menos pagos y ajustes frente a cuentas por pagar y mayor por proveedor. Detectar pagados con deuda. | Crítica |
| C05 Inventario | Cantidad por producto y serie frente al kardex. Valor a costo de los movimientos frente al mayor por cuenta. Detectar ventas sin salida, retornos duplicados y costos ausentes. | Crítica |
| C06 IVA | Bases e impuestos por tarifa y documento vigente frente a libros y mayor. Separar generado, descontable y no recuperable. | Crítica |
| C07 Partida doble | Débitos menos créditos por asiento publicado, líneas inválidas, cuentas ajenas y eventos obligatorios sin asiento o duplicados. | Crítica |
| C08 Balance | Activo menos pasivo y patrimonio, incorporando una sola vez resultado pendiente de traslado acumulado al corte. Conciliar resultado del intervalo con mayor. | Crítica |
| C09 Billeteras | Saldo por cliente y anticipos frente a pasivo, depósitos, aplicaciones y devoluciones. | Crítica |
| C10 Taller | Orden frente a consumos, recuperaciones, costos, garantías, abonos y facturas. Detectar doble salida o reintegro. Mostrar órdenes abiertas con costos pendientes de clasificación. | Crítica para diferencias, advertencia para revisión |
| C11 Retenciones | Auxiliares y mayor por concepto, tercero y período frente a parámetros vigentes y soportes. | Crítica |
| C12 Corte y reversión | Detectar movimientos aplicados tras el cierre a fechas bloqueadas, anulaciones incompletas, notas duplicadas y pagos sin origen. Distinguir operaciones válidas anteriores al cierre. | Crítica |

### RF-15 · Ejecución, estados y cierre

- Ejecutar manualmente, cada día a las 02:00 de Bogotá sobre el día anterior y antes del cierre. Horario inicial configurable. Usar el planificador existente en core/scheduler.py con exclusión por empresa, corte y versión entre procesos. Leer una instantánea consistente y guardar versión de reglas, parámetros, fuentes y marca de cambios. Si hay modificaciones relevantes durante o después, marcar desactualizado.
- Ejecución en cola → en curso → completa, parcial o fallida. Mostrar el error por control y permitir reintento. El fallo de una empresa no impide las demás. No duplicar casos al repetir el análisis. Una clave estable de empresa, control, período, origen y dimensión vincula observaciones sucesivas.
- Hallazgo abierto → en revisión → pendiente de comprobación → resuelto solo cuando una nueva ejecución completa del control y alcance confirme la corrección. Si reaparece, reabrir con historial. Una advertencia puede justificarse con evidencia, aprobador distinto del solicitante y vencimiento. Una diferencia crítica no admite dispensa. Una ejecución fallida no resuelve hallazgos.
- Antes de cerrar FiscalPeriod exigir resultados completos, vigentes y sin críticos pendientes para ese período. Un control obligatorio sin evidencia bloquea. Un control no aplicable requiere motivo verificable. Mostrar lista de obstáculos y enlaces. Bajo bloqueo del período, comprobar de nuevo que la versión de datos coincide y guardar ejecución, actor y hora de cierre en la misma transacción. Un movimiento concurrente debe forzar nueva revisión o ser rechazado. Prohibir rutas alternativas sin validación.

## 5. Contratos técnicos y seguridad

- **RF-16.** Modelos SQLAlchemy y migraciones Alembic para eventos y vínculos de origen, parámetros con vigencia, ejecución, resultado por control, hallazgo, observación histórica y acciones. Referenciar FiscalPeriod, JournalEntry, TreasuryTransaction y AuditLog. Índices por empresa, fecha, origen, estado y control. Restricción única de idempotencia. Conservar evidencia y reglas de cada ejecución sin sobrescribirlas al recalcular.
- **RF-17.** Cada tabla nueva de empresa incluye company_id, filtro ORM, RLS de PostgreSQL y pruebas con appuser. Aplicar verify_company_membership y permisos granulares en lectura, ejecución, gestión, justificación, exportación y cierre. Administrador y contador reciben permisos según configuración. Técnicos y vendedores sin acceso financiero global por defecto. Validar también enlaces, exportaciones y tareas programadas. Registrar actor, empresa, motivo, antes y después en AuditLog. Nunca exponer credenciales ni datos de otra empresa.
- **RF-18.** API propuesta bajo /api/v1/accounting/audit con company_id validado. POST /runs recibe período, corte y clave de idempotencia, devuelve 202 e identificador. GET /runs/{id} devuelve resumen y cobertura. GET /findings y GET /findings/{id} ofrecen filtros, paginación y evidencia. POST /findings/{id}/actions registra acciones con versión esperada. GET /findings/export genera CSV con los mismos filtros. POST /periods/{id}/close exige ejecución vigente. Respuestas 403 sin permiso, 404 para recursos fuera del alcance, 409 para conflictos o cierre bloqueado y 422 para datos inválidos. Mensajes de usuario en español.

## 6. Pruebas de aceptación obligatorias

Usar datos sintéticos aislados. Las cifras son variaciones en COP salvo indicación de saldo. Comprobar desde una sesión independiente tras confirmar o revertir. Cada defecto reproducido requiere una prueba que falle antes de la corrección y pase después.

| Caso | Preparación y resultado exigido | Cobertura |
|---|---|---|
| PA-01 | Con autoflush desactivado, vender una unidad de $100 + $19 IVA, costo $60. Débito caja $119 y costo $60, crédito ventas $100, IVA $19 e inventario $60. Margen $40. Stock 10 → 9 → 10 tras devolución total. | RF-03, RF-05, C01, C05–C08 |
| PA-02 | Cabecera $150 y detalle único $100 sin impuestos. Rechazar sin factura efectiva, asiento, cobro ni salida. | RF-02, RF-03 |
| PA-03 | Orden con una pieza de $60 facturada en $100. Al consumir y entregar, costo $60. Al recuperar y anular dos veces, stock final 10 tras partir de 10. Garantía sin cobro no genera ingreso. | RF-08, RF-09, C10 |
| PA-04 | Abono de $40 sobre orden de $100. Caja +$40, clientes $60 y estado parcial en API e interfaz. Al devolver $40 y anular, efecto neto cero. Si no hay devolución, reconocer saldo a favor. | RF-06, C01, C03, C10 |
| PA-05 | Facturar a crédito, cobrar después y anular con devolución completa. Caja $500 → $600 → $500, clientes sin saldo y ventas netas cero. Repetir con $30 de billetera y $70 de banco. | RF-01, RF-06, RF-08, C02, C03, C09, C12 |
| PA-06 | Comprar a crédito $100 y pagar. Débito proveedores $100, crédito caja $100. Caja $500 → $400. Sin caja válida, no persistir pago. Anular con reembolso real y comprobar saldo $500. Repetir al contado sin doble salida. | RF-07, RF-08, C04 |
| PA-07 | Cerrar el período e intentar venta, orden, pago, apertura, nota, asiento manual y reversión fechados dentro del mismo. Rechazar todos. Una corrección posterior autorizada no altera el corte anterior. | RF-04, RF-10, C12 |
| PA-08 | Factura mixta al 5 % y 19 %. Devolver solo la línea del 5 %. Verificar persistencia, base e IVA de esa línea y ningún cambio al 19 %. Repetir con borrador, rechazo y reintento. | RF-10, RF-11, C06 |
| PA-09 | Probar SIMPLE responsable y no responsable, IVA recuperable y no recuperable, cambio de año y cambio de vigencia. El auxiliar 350 coincide con retenciones y excluye estimación anual de renta. | RF-12, C06, C11 |
| PA-10 | Introducir un fallo tras cada paso de una compra o venta. Comprobar reversión completa. Simular dos cobros del último saldo, dos cancelaciones y dos cierres concurrentes en PostgreSQL. Solo un efecto válido. | RF-01, RF-02, RF-15 |
| PA-11 | Para cada C01–C12 crear un caso conforme y uno discrepante. Verificar importe, signo, origen, filtro y enlace. Incluir dos diferencias compensadas, apertura faltante, control fallido y taller no aplicable. | RF-13, RF-14 |
| PA-12 | Repetir ejecución, asignar, corregir, comprobar, reabrir y consultar historial. Simular dos trabajadores y caída parcial. Impedir cierre con crítico, ejecución obsoleta o modificación concurrente. Permitirlo con evidencia vigente. | RF-15, RF-16 |
| PA-13 | Con dos empresas, intentar consultar, exportar o actualizar casos cruzados. Verificar aislamiento ORM y RLS, permisos, ausencia de datos residuales en Vue y bitácora. | RF-17, RF-18 |
| PA-14 | Comparar saldo de enero y febrero con cobro en marzo. Febrero excluye marzo. Verificar patrimonio con utilidad acumulada y tras traslado, sin duplicación. | RF-04, RF-10, C03, C08 |

## 7. Plan de entrega y datos existentes

1. **Diagnóstico.** Crear pruebas de caracterización, vínculos y migraciones aditivas. Obtener línea base por empresa y período en modo lectura. Detectar falta de aperturas, períodos, terceros, cuentas vinculadas y costos. Clasificar como pendiente de revisión lo que no pueda reconstruirse con evidencia.
2. **Correcciones P0.** Resolver venta, costo, impuestos, tesorería, proveedores, taller, anulaciones y períodos. Mantener compatibilidad de lectura de documentos anteriores. Revisar referencias compartidas INV, WRN y movimientos sin identificador. No vincular por coincidencia de importe o texto únicamente.
3. **Controles y reportes.** Entregar RF-12 a RF-18 con panel, exportación, alertas internas, ejecución diaria, historial y simulación de cierre. Comparar contra conciliaciones manuales del contador para una empresa de cada modalidad. Probar migración y restauración sobre copia aislada.
4. **Saneamiento y activación.** Revisar diferencias históricas por empresa con soporte, responsable y aprobación. Toda corrección pasa por el flujo contable autorizado en un período abierto. Conservar documentos originales. Activar bloqueo obligatorio una vez verificados los saldos iniciales y las reglas. Si falla el despliegue, revertir la versión de aplicación conservando evidencia y mantener suspendido el cierre afectado.

**Definición de terminado.** PA-01 a PA-14 aprobadas y vinculadas a pruebas. Ejecutar pytest con SQLite y PostgreSQL con RLS, guardas de aislamiento del repositorio, compilación y verificación de flujos Vue. Documentar resultados, migración, restauración, permisos, matriz fiscal validada y guía de conciliación. Obtener conformidad del responsable contable antes de habilitar reportes definitivos y cierre obligatorio.
