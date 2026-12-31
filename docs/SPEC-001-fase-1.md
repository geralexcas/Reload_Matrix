# SPEC-001 · Evidencia y operación de la fase 1

[Lista de tareas](SPEC-001-tareas.md) · [Plan](SPEC-001-plan.md) · [Diagnóstico original](revision-contable-787df33.md)

## Antes de activar el backend

Los cambios se ensayaron sobre bases desechables. La aplicación requiere las tablas M1 y M2 y un único período abierto por empresa para cada fecha contable. Una empresa sin períodos no podrá registrar operaciones contables. No se sembraron períodos históricos ni se modificaron datos reales.

1. Respaldar y ensayar en una copia. Desde backend comprobar la revisión de Alembic. Las migraciones ac0011000001 y ac0011000002 parten de d8e9f0a1b2c3. Aplicarlas en una ventana controlada antes de arrancar la versión nueva. Verificar permisos del rol de aplicación sobre las tablas y secuencias nuevas.
2. Con DATABASE_URL de la instancia autorizada, ejecutar desde backend el diagnóstico sin cambios. Sustituir 1 por el identificador de la empresa. El resultado contiene información financiera y debe mantenerse fuera de Git.

```bash
python -m scripts.periodo_spec001 1
```

3. Comparar los períodos, aperturas, cuentas sin vínculo y referencias ambiguas con los soportes. Un pago sin asiento directo requiere revisión, pues puede estar incluido en el asiento de factura. Validar las fechas con el contador. Solo un operador autorizado puede usar la opción de escritura explícita. El siguiente ejemplo crea un intervalo inclusivo de fechas colombianas y rechaza traslapes.

```bash
python -m scripts.periodo_spec001 1 --crear-periodo 2027-01-01 2027-12-31
```

4. Ensayar apertura, factura y reversión en copia. No utilizar una degradación de esquema como mecanismo de recuperación después de registrar movimientos. El downgrade elimina las tablas nuevas. Conservar respaldo y evidencia antes de cualquier reversión.

## Evidencia por tarea

| Tarea | Comprobación |
|---|---|
| T01 | tests/test_spec001_flujos.py prepara empresas aisladas por modalidad, caja 500, banco 300 y capital 800, con cliente y proveedor. |
| T02 | tests/test_contabilidad.py consulta en una sesión distinta la salida, existencias, costo e IVA. Las pruebas de caracterización reprodujeron diez errores iniciales. T08 resolvió la discrepancia entre cabecera y líneas. |
| T03 | test_diagnostico verifica solo SELECT y aislamiento. app/services/accounting_diagnostic.py inventaría datos sin vincular documentos por coincidencia de texto. |
| T04 | test_vinculos comprueba dos aplicaciones sobre una línea y límite reversible. PostgreSQL 16 conservó el asiento INV-HIST durante la secuencia de migración M1 y M2, retroceso a la revisión anterior y nueva aplicación. |
| T05 | tests/test_spec001_integridad.py cubre fechas en Bogotá, falta de período, ambigüedad, cierre, versiones, asientos, compras, ventas, notas, aperturas y reversiones. Las fechas con hora sin zona se interpretan como UTC. |
| T06 | tests/integration/test_spec001_postgres.py verifica RLS habilitada y forzada en siete tablas, acceso por empresa, rechazo de escritura ajena y vínculo cruzado. scripts/check_tenant_guardrails.py verifica las consultas de servicios y API. |
| T07 | Se probaron fallos antes y después de flush, confirmación interna, reintento concurrente, conflicto de clave, cobro, transferencia, orden y envío simulado. |
| T08 | Se probó redondeo decimal, validación previa a NUMERIC, cuenta inactiva, ambos lados, descuadre, moneda y cabecera. El cálculo fiscal completo del detalle se aborda en T09 y T10. |

## Contrato de reintentos

Enviar el encabezado HTTP Idempotency-Key con un valor estable de hasta 120 caracteres por operación. Reutilizarlo con el mismo usuario, datos, operación y empresa devuelve la respuesta almacenada. Con datos distintos devuelve 409. Por compatibilidad, si se omite, cada petición recibe una clave interna distinta y no hay deduplicación entre peticiones. La integración de los formularios Vue corresponde a T13.

Se aplicó a creación, pago y anulación de facturas y compras, facturación y cancelación de órdenes, depósitos, retiros y transferencias de tesorería y depósitos y retiros de billetera. Los depósitos y retiros directos de tesorería admiten contra_account_id. El bloqueo por empresa prioriza la integridad y puede serializar operaciones simultáneas. Medir rendimiento antes de ampliar el despliegue.

Los envíos pendientes se guardan con el evento si el servicio solicita un envío. El adaptador debe utilizar la clave estable del envío para deduplicar ante pérdida de respuesta. Se probó con un receptor simulado. No se transmite a la DIAN ni se activa un trabajador de envíos reales en esta fase.

## Verificación

Ejecutar pytest -q desde backend con TEST_DB=sqlite. Las pruebas PostgreSQL adicionales se habilitan con SPEC001_PG_URL apuntando exclusivamente a rm_spec001_test, separada de la base de las fixtures. El rol debe carecer de privilegios de superusuario y BYPASSRLS. Usar las migraciones reales hasta M2. Preparar dos empresas desechables con identificadores 1 y 2, cada una con período abierto que cubra hoy, una revisión y un evento de prueba. El evento 2 debe pertenecer a la empresa 2. El rol necesita permisos de operación y acceso a secuencias. Nunca dirigir las fixtures generales a una base con datos que deban conservarse.

Los nueve casos xfail representan defectos abiertos, no pruebas satisfactorias. Revisar al implementar T10–T18 las salidas, costo e IVA de venta ordinaria, costo y cancelación de taller, abono y reversión del cobro posterior, libro de ventas y tres escenarios de proveedores. Mantener las expectativas contables y retirar cada marca al resolver su causa.
