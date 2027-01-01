# Verificación de la implementación de SPEC-002

## Alcance

La configuración inicial se guarda por empresa. Las empresas anteriores a la migración quedan en estado heredado. El acceso y los datos archivados conservan sus restricciones. Las empresas nuevas quedan pendientes hasta que un usuario autorizado de la empresa finalice el perfil.

La plataforma asigna las capacidades. El administrador de empresa completa su perfil en `/companies`. Los usuarios sin permisos reciben un aviso de configuración pendiente. Los saldos, inventario y asientos requieren sus propios flujos autorizados.

## Verificación local

- Backend con SQLite y medición de cobertura mediante `pytest -q --cov=app --cov-report=term-missing`: 280 pruebas aprobadas, 7 omitidas y 81,86 % de cobertura. Las pruebas omitidas dependen de PostgreSQL.
- Aceptación, aislamiento RLS y finalización concurrente en PostgreSQL 15 temporal con un rol sin privilegios de bypass: 11 pruebas aprobadas.
- Migración Alembic desde una base vacía y desde la revisión anterior con empresas activas, inactivas y archivadas. Se verificó que conservan sus datos y quedan heredadas.
- La reversión sin datos nuevos pasó. La reversión con una versión de configuración modificada fue rechazada.
- Frontend con Vitest, ESLint y compilación de Vue: 8 pruebas aprobadas, lint y compilación correctos.
- Se corrigieron los límites de fecha de los reportes contables en Colombia y se añadió una prueba de regresión de cambio de año.
- Las pruebas se ejecutaron en bases desechables. No se utilizaron datos ni credenciales de producción.

## Migración y restauración

Antes de desplegar, identificar el proyecto Compose y la base reales, detener escrituras durante la ventana de mantenimiento y obtener un respaldo completo. Verificar la restauración en una base aislada y conservar el respaldo fuera del volumen de PostgreSQL. Revisar también el volumen de archivos subidos.

La revisión Alembic es `ac0011000009`. Aplicar `alembic upgrade head` con el rol de migraciones y la conexión del entorno autorizado antes de habilitar el backend nuevo. Comprobar que las empresas previas figuren como heredadas y que una empresa de prueba nueva quede pendiente. Revisar acceso por permisos y capacidades antes de reabrir operaciones.

La reversión de esta revisión se bloquea si existen configuraciones nuevas o modificadas. En ese caso, conservar los datos y preparar una restauración supervisada desde el respaldo o una migración correctiva. No ejecutar `downgrade` a ciegas. Una restauración puede perder operaciones posteriores al respaldo y requiere un corte autorizado.

## Límites

La configuración de responsabilidad de IVA se registra de forma explícita. Las políticas fiscales vigentes y los requisitos de emisión conservan sus controles específicos. La configuración inicial no certifica habilitación ante la DIAN. Los registros de catálogo predeterminados no acreditan autorización de numeración.

El lint completo de Ruff presenta incidencias heredadas en el código previo. La revisión de las diferencias de lint no encontró un aumento por archivo y regla tras los ajustes de esta implementación.
