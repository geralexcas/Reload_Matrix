# Reload_Matrix · Revisión contable y tributaria de Colombia

**Base revisada** — rama master, revisión 787df33. Rutas relativas a backend/app salvo indicación expresa. Los códigos de cuenta de este informe son los internos del programa.

**Recomendación** — Conciliar ventas, costos, IVA, pagos y existencias antes de aprobar un cierre. La igualdad entre débitos y créditos no garantiza que el saldo de cada cuenta sea correcto. No ajustar documentos históricos de forma masiva sin verificar soportes, devoluciones reales y períodos.

## Qué se comprobó

Se ejecutaron 35 pruebas existentes de contabilidad, inventario y reparación con resultado satisfactorio. Adicionalmente se invocaron los servicios con las fábricas de tests/conftest.py, SQLite en memoria, empresa COMUN y catálogo predeterminado. Los ejemplos usan COP pequeños para facilitar la comprobación. Las cajas partieron de $500 operativos sin asiento de apertura, por lo que las comparaciones miden cambios, no saldos iniciales. Se usó Python 3.14 local. Faltan validaciones con PostgreSQL, concurrencia, seguridad por empresa, interfaz completa, documentos DIAN y libros reales. Esta revisión técnica no constituye certificación ni dictamen.

### P0 · Casos reproducidos que afectan cifras

| Operación | Resultado observado | Qué debe comprobar una prueba de regresión |
|---|---|---|
| Venta ordinaria de una unidad por $100 más $19 de IVA, costo $60 | Caja +$119. Ingreso $119, costo $0, libro de ventas con IVA $19. Stock inicial 10, tras vender 10 y al anular 11. | Ingreso $100, IVA generado $19, costo $60, margen $40. Existencias 10 → 9 → 10. |
| Misma ruta con cabecera $150 y única línea de $100 sin impuestos | Aceptó la factura pagada y aumentó la caja en $150. | Recalcular en servidor y rechazar diferencias antes de cobrar. |
| Orden lista con un repuesto de costo $60 facturado a $100 | El borrador redujo existencias de 10 a 9 y reconoció costo $0. Cancelar la orden dejó 11. | Registrar una salida valorizada y, si se recupera la pieza, una sola entrada por su costo histórico. |
| Cobro directo de orden por $100 con pago de $40 | PAID, caja operativa +$40 y cuenta contable de caja +$100. Al anular quedaron $40 en la caja operativa. | Con abonos habilitados, caja +$40 y cartera $60. Confirmar el reembolso o reconocer un saldo a favor. |
| Cobro posterior completo y anulación de la orden | Caja operativa $500 → $600 → $500. El mayor dejó movimientos netos de +$100 en caja y −$100 en clientes. El libro de ventas todavía sumó $100. | Identificar y revertir cada asiento y pago aplicable. Con devolución total y sin saldo pendiente, el efecto neto debe ser cero. |
| Compra a crédito por $100 y pago completo en efectivo | Caja $500 → $400. Compra PAID. Solo quedó el asiento de compra y la deuda siguió en proveedores. Sin caja configurada también aceptó PAID. | Débito proveedores $100 y crédito caja $100. Sin cuenta válida, rechazar sin modificar estado. |
| Anulación de esa compra pagada | Falló por falta de cuenta de contrapartida en el depósito. | Registrar devolución del proveedor únicamente si se recibió. De lo contrario, reconocer el derecho de cobro. |
| Período fiscal marcado cerrado y nueva factura de taller sin pago | Se contabilizaron $100 de ingreso con estado DRAFT. | Impedir afectación del período cerrado. Separar borrador, entrega, causación y cobro. |

### Causas y correcciones

1. **Venta ordinaria.** En core/database.py:33 la sesión tiene autoflush desactivado. En services/invoicing_service.py:219-268 se agregan renglones por identificador y se lee la relación antes de sincronizarlos. El cálculo en líneas 130-143 toma el total de cabecera cuando no ve detalles. Como control experimental, con autoflush habilitado en la sesión de prueba se obtuvieron ingresos $100, costo $60 y stock 9, que volvió a 10 al anular. Corregir localmente asociando las líneas o haciendo flush y recargando antes de calcular. Validar cantidad, descuentos, impuestos y totales. La prueba tests/test_contabilidad.py:218-227 consulta el producto pero solo comprueba HTTP 200. Debe comparar los valores.
2. **Taller.** En services/repair_service.py:620-740 todos los conceptos se tratan como piezas, se usa unit_cost como precio, la mano de obra queda en cero, se fuerza IVA cero en las líneas y se omite total_cost al generar el asiento normal. Con impuesto en la orden puede diferir también la suma de los créditos. Separar precio de venta, costo real, horas, descuentos, repuestos y cobertura por línea. Mantener la fecha de recepción independiente de la fecha económica. Unificar el cálculo con la venta general.
3. **Anulación.** services/repair_service.py:437-476 reintegra piezas y llama a services/invoicing_service.py:488-519 que las reintegra de nuevo. Esta última función confirma la transacción internamente y la orden captura errores de cancelación. Hacer una transacción por operación, con reversión completa si falla. Vincular movimientos originales y marcar cantidades recuperadas. Una garantía usa referencia WRN y debe tener su propia reversión.
4. **Recaudo.** services/accounting_service.py:2388,2600 asigna la misma referencia INV a factura y cobro posterior. La anulación toma el primer asiento. El depósito directo de taller usa otra referencia en services/repair_service.py:742-756. Usar identificadores de factura, pago, reembolso y asiento, con unicidad por evento. El modal frontend/src/components/POSPaymentModal.vue:113,185-226 anuncia abonos, pero el servicio interpreta is_paid como pago total. Separar valor recibido, aplicado, cambio y saldo.
5. **Proveedores.** services/purchase_service.py:576-670 retira con skip_journal_entry, elige la primera cuenta, omite la salida si no existe y captura errores. El retiro tiene commit activado por defecto en services/treasury_service.py:436-448. En compras de contado evitar duplicar el crédito a caja ya causado. En compras financiadas crear el asiento del pago. Las líneas 226-268 admiten fallos de inventario o contabilidad como advertencias. Cambiar a una operación indivisible y probar falta de fondos y dos pagos simultáneos. La anulación en líneas 542-567 no aporta la contrapartida exigida por tesorería.
6. **Cierre.** services/accounting_service.py:318-358 valida períodos al publicar manualmente. Los generadores automáticos en 2386-2395, 2599-2608 y 3017-3026 usan hora actual y publican directamente. Centralizar la validación por empresa y fecha contable local, conservar la fecha del soporte y registrar correcciones autorizadas en período abierto. Comparar diciembre y enero con un documento ingresado tarde.

### Asientos de referencia para validar

| Hecho económico | Débito | Crédito |
|---|---|---|
| Venta gravada del ejemplo, a crédito | Clientes 119 | Ventas 100 e IVA generado 19 |
| Salida del bien | Costo de ventas 60 | Inventarios 60 |
| Abono posterior | Caja 40 | Clientes 40 |
| Compra financiada sin IVA del ejemplo | Inventarios 100 | Proveedores 100 |
| Pago al proveedor | Proveedores 100 | Caja 100 |
| Anticipo de reparación pendiente de aplicar, sin causación fiscal en el ejemplo | Caja 40 | Anticipos de clientes 40 |
| Aplicación posterior a factura | Anticipos de clientes 40 | Clientes 40 |

## Colombia · Riesgos identificados por lectura del código

- **Formulario equivocado.** api/v1/routers/accounting.py:713-735 y services/accounting_service.py:3083-3138 devuelven una estimación anual de renta bajo el número 350. El [350 de la DIAN](https://muisca.dian.gov.co/WebFormReteFuente350v3/) corresponde a retenciones. La DIAN identifica el [110 para renta de personas jurídicas](https://www.dian.gov.co/impuestos/sociedades/Paginas/Renta-personas-juridicas.aspx). Retirar esa identificación. Cambiar el número tampoco convierte la utilidad contable multiplicada por una tarifa en una declaración fiscal.
- **UVT y retenciones.** core/config.py:43 trae $49.738 de fábrica. Para 2026 corresponde $52.374 según la [Resolución DIAN 000238 de 2025](https://normograma.dian.gov.co/dian/compilacion/docs/resolucion_dian_0238_2025.htm). Verificar el valor efectivo por despliegue. A modo aritmético, 27 UVT pasan de $1.342.926 a $1.414.098 antes de aproximaciones. No aplicar esa base indistintamente. services/accounting_service.py:1299-1441 usa porcentajes fijos y consulta Invoice sin incorporar directamente Purchase. Conciliar retenciones causadas por concepto, tercero, calidad tributaria y vigencia. La [comunicación DIAN 070 de 2026](https://www.dian.gov.co/Prensa/Paginas/NG-Comunicado-de-Prensa-070-2026.aspx) ilustra por qué se necesita historial normativo.
- **SIMPLE e IVA.** services/accounting_service.py:1164,2350-2420,2998-3048 equipara SIMPLE con no responsable. Configurar por separado régimen, responsabilidad según RUT, tratamiento de la operación e IVA descontable o mayor valor del costo. Revisar [Estatuto Tributario, artículos 437, 485, 488, 490, 908 y 915](https://normograma.dian.gov.co/dian/compilacion/docs/estatuto_tributario.htm).
- **Notas y libros.** services/accounting_service.py:839-850,963-1015,1190-1226 incluye documentos sin filtrar suficientemente su estado y revierte IVA proporcionalmente. Si se devuelve solo una línea al 5 % de una factura mixta, no se debe prorratear entre ambas tarifas. Verificar persistencia desde una sesión nueva. En api/v1/routers/invoicing.py:209-229 el alta de nota llama a services/credit_debit_note_service.py:16-55 sin confirmar la transacción y core/database.py:42-47 cierra la sesión. Probar emisión, aceptación, rechazo, asiento, devolución física y reembolso como eventos diferenciados.

## Mejoras y orden de trabajo

1. **Antes del siguiente cierre.** Por empresa, extraer documentos, asientos y movimientos. Buscar ventas con productos sin salida, anulaciones con dos entradas, recaudos sin reversión y compras pagadas con deuda. Conciliar caja por turno, bancos por extracto, clientes y proveedores por documento, IVA por tarifa y kardex valorizado frente al mayor. Validar cada diferencia con el responsable antes de ajustar.
2. **Todos los negocios.** Incorporar alertas de descuadre con acceso al comprobante, cobros mixtos, cuentas de tránsito para datáfonos, comisiones y conciliación de billeteras contra anticipos por tercero. En services/invoicing_service.py:270-308 y services/accounting_service.py:2440-2480 verificar que lo aplicado al saldo del cliente coincida con el asiento incluso con pago parcial. Exigir una cuenta explícita cuando haya varias cajas o bancos.
3. **Talleres.** Controlar equipos en custodia por serie sin sumarlos al inventario propio. Registrar reservas, consumos, devolución física, anticipos y piezas no recuperables. Calcular margen por orden con horas, subcontratos y costo de repuestos. Separar garantía propia, recuperación del fabricante y cortesía. Revisar trabajos en proceso al cierre según política contable.
4. **Criterio de salida.** Automatizar los escenarios de la tabla, simular fallos entre pasos y repetirlos en PostgreSQL. Un segundo intento de cobro o anulación debe conservar el mismo saldo y movimiento. Validar también que un balance cuadrado coincida con los auxiliares y los documentos vigentes.
