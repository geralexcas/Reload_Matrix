# Constitución de Reload_Matrix

**Ruta oficial** `docs/constitution.md`  
**Versión** 1.0.0  
**Estado** Propuesta inicial para aprobación del propietario

## 1. Propósito y alcance

Reload_Matrix es una aplicación contable y operativa para pequeñas y medianas empresas en Colombia. Atiende comercio, servicios y talleres de reparación. La administración de plataforma gestiona empresas y sus capacidades. Cada empresa opera dentro de su propio contexto.

Esta constitución orienta las especificaciones, el diseño, el código, las pruebas y las revisiones. Describe reglas para el trabajo futuro. La existencia de una regla no certifica que todo el código actual la cumpla.

## 2. Principios de producto

1. **Empresa y plataforma.** Distinguir la administración global de la administración de cada empresa. La plataforma administra el ciclo de vida de las empresas. Los usuarios de empresa actúan con permisos explícitos dentro de su alcance.
2. **Capacidades por plan.** El producto contempla un plan Básico con inventario, POS y facturación básica, un plan Pro con contabilidad y un plan Taller con recepción y reparación, que puede acompañar al Básico o al Pro. Las especificaciones deben declarar las capacidades aplicables y cómo se autorizan. No asumir que el nombre de un plan basta para habilitar operaciones.
3. **Taller y otros negocios.** Mantener los flujos comerciales y contables utilizables sin el módulo de taller. En taller distinguir la custodia de equipos de terceros del inventario propio, conservar propietarios, seriales y órdenes, y vincular entregas y garantías con su origen.
4. **Configuración verificable.** Los datos de identidad, régimen, responsabilidad tributaria y fechas tienen significados distintos. No inferir obligaciones fiscales solo a partir del régimen. Las reglas tributarias deben tener fuente, vigencia y validación del responsable competente.
5. **Trazabilidad.** Los cambios sensibles y económicos deben poder relacionarse con empresa, usuario, documento, fecha y motivo. Conservar el histórico y registrar correcciones por los flujos autorizados.

## 3. Arquitectura y herramientas

1. Mantener un monorepositorio con `backend/`, `frontend/` y documentación. Los archivos de operación y especificaciones se organizan de forma explícita en el repositorio.
2. Backend con FastAPI, SQLAlchemy, Pydantic, PostgreSQL y Alembic. Los routers gestionan HTTP y delegan reglas de negocio a servicios. Los modelos y esquemas definen persistencia y contratos.
3. La lógica de negocio de dominio debe ser determinista y usar solo la biblioteca estándar de Python. SQLAlchemy, Pydantic y las integraciones se usan en las capas de persistencia, validación, transporte y servicios externos. El código heredado mezcla estas responsabilidades y se separará al trabajar sobre los flujos afectados. Evitar dependencias nuevas sin justificación.
4. Frontend con Vue 3, Vue Router y Vuex. Mantener la arquitectura existente de Options API y módulos de estado. Usar el cliente HTTP centralizado y los mecanismos de internacionalización del proyecto.
5. Usar pnpm para instalar y ejecutar herramientas frontend. Versionar el archivo de bloqueo correspondiente. Evitar generar archivos de bloqueo de otros gestores.
6. Ejecutar servicios mediante Docker Compose. Las configuraciones de desarrollo, pruebas y producción deben mantener separados sus datos y secretos.

## 4. Seguridad y aislamiento

1. Toda operación protegida debe autenticar al usuario activo y comprobar en el servidor el permiso requerido y la pertenencia a la empresa. Un rol visible en la interfaz no sustituye la autorización del servidor.
2. Las consultas y escrituras sobre datos de empresa deben delimitarse por empresa. Las relaciones entre registros de empresas distintas deben rechazarse. Las excepciones de plataforma requieren autorización explícita y contexto de empresa cuando corresponda.
3. Mantener las defensas ORM y RLS de PostgreSQL. Las tablas nuevas con datos de empresa deben incorporar aislamiento y pruebas con un rol de aplicación sin privilegios de bypass. Revisar especialmente SQL directo y operaciones masivas. SQLite no demuestra RLS.
4. No incluir secretos, credenciales, tokens ni datos reales de clientes en código, pruebas, registros o documentación versionada. Gestionar secretos por configuración externa y limitar su exposición en errores y auditorías.
5. Las operaciones de plataforma, archivos históricos y respaldos requieren permisos adecuados y trazabilidad. Los datos archivados se conservan según su política de acceso. No reactivar ni transformar históricos de forma implícita.

## 5. Integridad contable y operativa

1. Calcular importes monetarios con `Decimal` y precisión explícita. Documentar redondeo, moneda y fecha económica. No usar flotantes binarios como fuente de importes contables.
2. Un asiento publicado debe tener líneas válidas, débitos y créditos cuadrados y cuentas pertenecientes a la empresa. Los efectos económicos requieren un período abierto aplicable. Una apertura requiere el flujo y soporte contable autorizados.
3. Mantener consistencia entre documentos, inventario, tesorería, cartera y contabilidad. Una operación económica debe confirmar conjuntamente sus efectos obligatorios o revertirlos ante un error. Evitar efectos duplicados al reintentar y conservar identificadores de origen.
4. Diferenciar borrador, causación, entrega, pago y estado fiscal. No registrar pagos o salidas por el mero hecho de crear un borrador. Las anulaciones y devoluciones deben conservar la trazabilidad de los originales y sus contrapartidas.
5. Los controles y reportes deben indicar empresa, período y corte. Una ausencia de datos, un fallo o una configuración incompleta no equivalen a conformidad. No ajustar saldos automáticamente para ocultar diferencias.
6. Las integraciones externas deben conservar el estado de envío y permitir reintentos seguros. La emisión tributaria y las obligaciones aplicables requieren validación propia. No asumir que una prueba técnica equivale a cumplimiento ante la DIAN.

## 6. Datos y migraciones

1. Modificar el esquema mediante migraciones Alembic revisadas. Verificar restricciones, claves, índices y políticas de aislamiento. Evitar borrar o reconstruir históricos de manera implícita.
2. Probar migraciones sobre bases aisladas con datos representativos. Documentar compatibilidad, respaldo, restauración y límites de reversión. No ejecutar migraciones ni correcciones sobre producción sin autorización explícita.
3. Las empresas existentes deben conservar sus datos y comportamiento salvo cambios expresamente definidos y probados. Los cambios en contratos públicos requieren evaluar consumidores y compatibilidad.
4. Una consulta o configuración inicial no debe producir efectos económicos sin una operación autorizada. Documentar los datos de catálogo creados durante el alta.

## 7. Código e interfaz

1. Mantener servicios cohesionados, contratos explícitos y nombres comprensibles. Para código nuevo usar identificadores en español según las instrucciones del propietario. Respetar contratos públicos, nombres de bibliotecas y convenciones heredadas cuando renombrarlos rompa compatibilidad. Las traducciones o renombrados masivos requieren una tarea explícita.
2. Los mensajes dirigidos al usuario deben estar en español, describir el problema y evitar exponer detalles internos. Usar internacionalización cuando la vista ya la utilice.
3. Las vistas deben manejar carga, error, ausencia de datos y reintentos. Los cambios de empresa y cierre de sesión deben limpiar el estado sensible. Las validaciones del cliente complementan las del servidor.
4. Registrar las acciones sensibles con contexto suficiente para revisión. Evitar contraseñas y secretos en los registros de auditoría.

## 8. Pruebas y entrega

1. Backend con pytest y httpx cuando se prueben endpoints. Frontend con Vitest, Vue Test Utils y jsdom como herramientas de prueba. Ubicar las pruebas frontend en `frontend/pruebas/`.
2. Cubrir escenarios válidos, errores, permisos, aislamiento entre empresas y efectos económicos. Las pruebas deben usar datos sintéticos y bases desechables. Las pruebas de concurrencia, migración y RLS que dependan de PostgreSQL deben ejecutarse en PostgreSQL aislado.
3. Ejecutar al terminar una tarea `cd backend && pytest -q` y, cuando exista el toolchain frontend, `pnpm --dir frontend probar`. Informar fallos, omisiones y limitaciones. No declarar aprobadas pruebas no ejecutadas.
4. Mantener la meta de cobertura backend del 80 % establecida en la configuración y verificarla con `pytest --cov=app --cov-report=term-missing` desde `backend/`. Una suite sin medición no acredita esa cobertura.
5. Revisar lint, controles de aislamiento y compilación según el alcance. Los cambios que afecten permisos, datos o contabilidad requieren pruebas específicas y revisión de sus riesgos.

## 9. Especificaciones y gobierno

1. Leer esta constitución y la especificación activa antes de modificar código. Las nuevas especificaciones se ubican en `specs/` cuando se creen. Las especificaciones existentes en `docs/` conservan su ubicación hasta una decisión explícita de migración.
2. No modificar archivos de `specs/` sin petición explícita del propietario. Respetar igualmente el alcance solicitado para las especificaciones existentes en `docs/`.
3. Una especificación debe identificar objetivo, alcance, exclusiones, reglas de negocio, permisos, datos, migración, criterios de aceptación y pruebas. Distinguir hechos observados de decisiones pendientes.
4. Resolver conflictos siguiendo las instrucciones explícitas del propietario y las restricciones de seguridad aplicables. Si dos reglas del proyecto se contradicen y no hay una instrucción que determine la prioridad, registrar el conflicto antes de efectuar el cambio afectado.
5. Los cambios de esta constitución requieren petición explícita del propietario. Registrar la versión y el motivo cuando cambien sus principios. Las excepciones deben documentar alcance, justificación y responsable.

## 10. Evidencia y límites de esta versión

La revisión inicial tomó como referencia `backend/app/core/tenant_context.py`, `backend/app/api/v1/deps.py`, los servicios contables, los modelos SQL, `frontend/src/router/`, los módulos Vuex, `backend/pyproject.toml`, los archivos Compose y `.github/workflows/ci.yml`.

El código actual incluye rutas y servicios contables, permisos y aislamiento por empresa. El catálogo comercial de planes requiere confirmación técnica antes de dar por implementadas todas sus capacidades. Las reglas anteriores fijan el comportamiento esperado.

El CI observado todavía utiliza npm en frontend y permite fallos de lint. El flujo objetivo de esta constitución usa pnpm y exige informar los resultados de verificación. Esta versión documental no modifica el CI ni certifica el cumplimiento completo del código.
