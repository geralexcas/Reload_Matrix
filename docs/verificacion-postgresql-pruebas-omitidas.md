# Verificación de las seis pruebas PostgreSQL

Se ejecutaron los seis casos omitidos por la suite SQLite en PostgreSQL 16 local y desechable.

| Grupo | Resultado |
|---|---|
| SPEC-001, aislamiento, concurrencia, reversiones y cierre | 4 aprobadas |
| RLS con rol sin BYPASSRLS | 1 aprobada |
| Doble cobro de taller sobre copia restaurada | 1 aprobada |

La copia del respaldo autorizado se restauró en un contenedor temporal. Solo en ese clon se configuraron un período abierto y una política de IVA sintéticos para satisfacer las precondiciones del ensayo. El contenedor y su almacenamiento temporal se eliminaron al terminar.

Se corrigió el ensayo de doble cobro para sincronizar las solicitudes antes del bloqueo de empresa y comprobar las referencias de pago generadas por el libro de movimientos.

## Reproducción

Desde `backend/`, usar únicamente bases desechables. La suite de fixtures puede crear y eliminar tablas.

- `tests/integration/test_spec001_postgres.py` requiere `SPEC001_PG_URL` hacia `rm_spec001_test` migrada, dos empresas y sus períodos, revisiones y evento de prueba, con rol restringido.
- `tests/unit/test_tenant_isolation.py::TestRLSBypassBlocked` requiere `TEST_DB=postgres` y `DATABASE_URL` hacia una base desechable.
- `tests/integration/test_doble_cobro_taller_pg.py` requiere `PROBAR_DOBLE_COBRO_PG=1` y `DATABASE_URL` hacia `ventaspos_doble_cobro_pytest`, un clon autorizado con los datos y la configuración necesarios.

Mantener las credenciales fuera de Git. Nunca ejecutar estas pruebas contra producción.
