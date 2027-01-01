# SPEC-002 · Configuración inicial de empresas

**Proyecto** Reload_Matrix  
**Versión** 1.1 · Propuesta para revisión  
**Alcance** Alta desde la plataforma y configuración inicial por el administrador de empresa.  
**Referencias** [Constitución](constitution.md) y [SPEC-001](SPEC-001-control-auditoria-contable.md).

## 1. Objetivo y alcance

Una empresa nueva queda pendiente de configuración. Al ingresar un usuario de esa empresa con permiso de edición, la aplicación lo dirige a `/companies` hasta que finalice. El administrador de plataforma conserva su listado y gestiona la asignación de capacidades. La finalización habilita la navegación normal según permisos y capacidades.

Incluye persistencia del estado, perfil mínimo, capacidades contratadas, autorización en servidor, navegación, auditoría y migración compatible. Quedan fuera la emisión automática, la configuración tributaria completa, el registro de aperturas, la transferencia de históricos y el despliegue en producción.

## 2. Base observada

- El alta de plataforma vuelve a `/platform/tenants`; el ingreso de empresa va a `/dashboard`.
- `/companies` y `/setup` usan `SetupView.vue`. La segunda ruta no tiene actualmente `requiresAuth`.
- `CompanyCreate` permite omitir `admin_user`. `CompanyUpdate` hereda campos obligatorios de `CompanyBase`.
- `create_company` crea el plan de cuentas predeterminado y resoluciones de catálogo para venta y reparación. El alta actual contiene varios commits.
- La autorización distingue al administrador de plataforma sin empresa de los usuarios de empresa con permisos explícitos. La selección local de empresa no acredita pertenencia.
- No se identificó un catálogo persistente de capacidades en los componentes revisados. Los valores de `regimen` existentes mezclan conceptos y no acreditan responsabilidad de IVA.

## 3. Reglas funcionales

### RF-01 · Estado y transiciones

Persistir por empresa el estado `pendiente`, `completada` o `heredada`. Una empresa nueva queda pendiente incluso si todos los datos ya están diligenciados. Solo una finalización explícita y validada la pasa a completada. Registrar fecha UTC y usuario que finaliza. El estado heredada identifica empresas anteriores a la migración y no afirma que su perfil haya sido validado.

Una empresa completada o heredada sigue operativa según sus permisos. La plataforma o un usuario de empresa con `company:update` puede solicitar revisión del perfil. La solicitud queda registrada y visible, sin suspender operaciones ni cambiar el estado de acceso. Al completar la revisión con las mismas validaciones se retira la solicitud y se registra la nueva fecha y responsable. La primera finalización de una empresa heredada la pasa a completada. Para finalizar una revisión se exige un catálogo explícito de capacidades y el perfil mínimo válido. Una empresa heredada sin catálogo conserva su acceso anterior hasta la asignación explícita por plataforma. No reactivar empresas inactivas ni archivadas.

Una edición ordinaria de un perfil completado no puede dejar inválidos sus campos obligatorios. Los cambios de identidad o capacidades quedan auditados. Un cambio de capacidades de una empresa completada o heredada mantiene su acceso general y solicita revisión si aparecen requisitos nuevos. Las operaciones de la capacidad nueva exigen sus propias validaciones. Una empresa pendiente sigue pendiente al guardar.

### RF-02 · Capacidades y autorización

La plataforma asigna y modifica las capacidades. Persistirlas por empresa en el servidor. El catálogo inicial contempla `inventario`, `pos`, `facturacion_basica`, `contabilidad` y `taller`. El perfil Básico incluye las tres primeras, Pro añade contabilidad y Taller añade recepción y reparación al conjunto Básico o Pro. El servidor valida esas combinaciones. Los usuarios de empresa no pueden modificar las capacidades contratadas.

Para empresas nuevas, el alta exige una combinación válida de capacidades. Inventario y movimientos de existencias requieren `inventario`. POS, ventas y facturación básica requieren `pos` o `facturacion_basica` según la operación. Asientos, períodos y controles contables requieren `contabilidad`. Recepción, reparación y garantías requieren `taller`. Los servicios compartidos de terceros y consulta de perfil mantienen sus permisos propios. Las operaciones auxiliares de compras y tesorería deben validar la capacidad del flujo de origen y sus permisos. La matriz de rutas y operaciones queda cubierta por pruebas de autorización.

El nombre comercial del plan no concede permisos. En cada operación protegida el servidor comprueba usuario activo, pertenencia, permiso granular y capacidad aplicable. La plataforma puede administrar empresas y capacidades mediante autorización explícita y contexto de la empresa destino. Puede leer y editar el perfil de destino con su permiso global de administración. Esa excepción permite consultar y gestionar la configuración, sin finalizar en nombre del administrador de empresa. Un usuario de otra empresa recibe denegación. No confiar en el identificador de `sessionStorage`.

La capacidad de taller no se requiere para comercio o servicios. Los requisitos de facturación electrónica y otras integraciones conservan sus controles propios. Esta SPEC no concede habilitación fiscal ni modifica la política de emisión electrónica.

### RF-03 · Alta y perfil mínimo

El alta de plataforma conserva los campos obligatorios actuales de identidad y la validación de contraseña cuando se envía administrador. Si se omite `admin_user`, la empresa queda pendiente y la plataforma ve «Sin administrador asignado». La plataforma puede asignarlo mediante la gestión autorizada de usuarios de esa empresa. No se habilita operación económica por esta omisión.

Para finalizar, todos los planes requieren nombre o razón social, NIT, DV, representante legal, fecha de inicio de actividades, régimen registrado y una respuesta explícita sobre responsabilidad de IVA. Esta última admite sí, no o sin definir durante el borrador. Sin definir impide finalizar. La selección no se infiere del régimen ni de un valor predeterminado. Se conserva el significado de la fecha de inicio de actividades, independiente del período contable.

Validar en servidor campos de texto no vacíos tras recortar espacios, formato del NIT, DV numérico y su correspondencia con el NIT mediante el cálculo colombiano usado por el proyecto. Validar la fecha como fecha de calendario y el régimen contra los valores admitidos por el contrato existente. Comprobar unicidad del NIT según las reglas vigentes, incluyendo la política existente de archivo. Los datos heredados sin validación se conservan hasta una edición o revisión explícita.

Dirección, teléfono, correo, logo y textos de documentos son opcionales para finalizar el perfil. Validar el formato del correo cuando se informe. La emisión valida sus requisitos específicos antes de operar. La carga del logo es independiente del guardado del perfil. Un fallo del logo no revierte los datos ya guardados ni marca el perfil como completado.

### RF-04 · Requisitos por capacidad

| Capacidades | Requisitos adicionales para finalizar | Comprobaciones al operar |
|---|---|---|
| Básico | Perfil mínimo de RF-03 | Inventario, POS y facturación validan sus datos y permisos propios. |
| Pro | Perfil mínimo de RF-03 y capacidad de contabilidad registrada | Antes de contabilizar se exige período abierto, cuentas válidas y soporte según SPEC-001. |
| Básico + Taller | Perfil mínimo de RF-03 y capacidad de taller registrada | La recepción valida propietario, equipo y orden según el flujo de taller. |
| Pro + Taller | Requisitos de Pro y Taller | Se aplican ambos controles operativos. |

El período, los saldos de apertura y la creación de equipos no son requisitos de finalización del perfil. No se crean cajas, bancos, existencias, movimientos, períodos ni asientos por guardar o finalizar. El alta mantiene el plan de cuentas y las resoluciones de catálogo existentes. Estos registros de catálogo no acreditan autorización de numeración ni habilitación ante la DIAN. La emisión requiere su validación específica.

### RF-05 · Contratos de configuración

Las rutas siguientes son parte del contrato propuesto. Todas requieren autenticación y autorización en servidor.

| Método y ruta | Comportamiento |
|---|---|
| `GET /api/v1/companies/{id}/configuracion-inicial` | Devuelve estado, revisión solicitada, capacidades, requisitos pendientes y versión del perfil. Requiere acceso de lectura a la empresa. |
| `PATCH /api/v1/companies/{id}/configuracion-inicial` | Guarda solo los campos de perfil enviados. Requiere `company:read` y `company:update` de la empresa, o autorización global de plataforma. Permite omitir campos obligatorios para finalizar y valida los presentes. |
| `POST /api/v1/companies/{id}/configuracion-inicial/finalizar` | Revalida en servidor y finaliza de forma transaccional. Requiere un usuario activo de la empresa con `company:read` y `company:update`. En una empresa completada o heredada sin revisión solicitada no genera cambios. |
| `POST /api/v1/companies/{id}/configuracion-inicial/solicitar-revision` | Registra una solicitud sin bloquear operaciones. Requiere `company:update` en la empresa o autorización explícita de plataforma. |
| `PUT /api/v1/companies/{id}/capacidades` | Solo plataforma. Valida y guarda la combinación de RF-02. Registra cambios y revisión pendiente cuando corresponda. |

El perfil de sesión expone únicamente el estado de la propia empresa para decidir la navegación, incluso sin permiso de lectura del perfil empresarial. El administrador de plataforma no necesita una empresa asignada.

La versión cambia al modificar el perfil, logo, capacidades, estado o solicitud de revisión. El logo conserva su operación independiente y aplica la misma precondición de versión. Los campos omitidos en PATCH se conservan. Un valor nulo solo elimina un campo opcional. Se rechazan campos desconocidos o de control. Las solicitudes de revisión repetidas no duplican eventos mientras exista una solicitud pendiente.

La respuesta de consulta y guardado incluye los campos de perfil autorizados, `estado`, `capacidades`, `pendientes`, `revision_solicitada` y `version`. No incluye contraseñas ni secretos. La finalización devuelve el estado resultante. La consulta devuelve también un ETag derivado de la versión. Guardado, finalización, solicitud de revisión y cambios de capacidades requieren `If-Match` con el ETag leído. La ausencia de la precondición devuelve 428 y una versión obsoleta devuelve 409 sin sobrescribir datos. Una repetición de la misma finalización ya confirmada devuelve el resultado vigente sin duplicar auditoría si no hubo cambios posteriores. En otro caso devuelve 409.

Las respuestas usan 401 para sesión inválida, 403 para permisos o pertenencia insuficientes, 404 para recurso inexistente accesible al solicitante, 422 para campos o requisitos inválidos y 409 para conflicto de versión. La precondición ausente devuelve 428. Para un identificador ajeno, denegar antes de consultar su existencia. Los errores de validación identifican campos y motivos en español. No revelar información de otras empresas mediante respuestas o errores.

La ruta existente `PUT /api/v1/companies/{id}` conserva el cuerpo completo para consumidores actuales e incorpora la precondición `If-Match`. Es un cambio de contrato HTTP que requiere actualizar los consumidores antes de activar la exigencia. Sus escrituras deben respetar las mismas validaciones de identidad, aislamiento, versión y estado. Los campos de estado, capacidades y auditoría no son editables por esa ruta. No se permite cambiar NIT, DV o razón social por estas rutas cuando existan documentos emitidos. Los procedimientos autorizados de archivo quedan fuera de esta SPEC y conservan sus restricciones y trazabilidad.

### RF-06 · Navegación y operación pendiente

1. El administrador de plataforma vuelve a `/platform/tenants` tras el alta. Al ingresar mantiene ese destino.
2. Un usuario de empresa pendiente con `company:read` y `company:update` llega a `/companies` tras cargar su perfil y la empresa autorizada. El guard aplica lo mismo en recargas y enlaces directos. Se permiten configuración, sesión y cierre de sesión. `/setup` exige autenticación y sigue la misma política.
3. Un usuario pendiente sin alguno de esos permisos recibe un aviso de contactar al administrador y puede cerrar sesión o consultar su perfil. No puede finalizar ni operar. Para empresas pendientes el servidor rechaza escrituras económicas y operaciones de negocio, incluso por acceso directo a API. Se permiten autenticación y renovación de sesión, perfil propio y las operaciones de configuración de RF-05 autorizadas para el usuario, incluida la carga del logo. También se permiten las operaciones de plataforma descritas. No se permite acceso a los módulos de negocio ni por tareas en segundo plano en nombre de la empresa pendiente.
4. Una empresa completada o heredada conserva la navegación habitual según permisos. Tras finalizar, el usuario va a `/dashboard`. Una visita posterior a `/companies` permite consultar o editar según permisos.
5. Sin empresa asignada no se consulta una empresa arbitraria. La plataforma conserva su flujo. Para un usuario de empresa sin asignación se muestra un aviso y se permite cerrar sesión.
6. Al cambiar empresa o cerrar sesión se limpia el estado sensible. Una respuesta tardía de otra sesión o empresa se descarta. Si falla la consulta de estado se muestra error y opción de reintento. No se presume que la empresa está completada.

### RF-07 · Auditoría y concurrencia

Registrar alta, finalización, solicitud de revisión y cambios sensibles de identidad o capacidades con empresa, actor, fecha y acción. La solicitud de revisión y los cambios de identidad o capacidades requieren un motivo registrado. Guardar cambios y auditoría en la misma transacción. Los registros no incluyen contraseñas, tokens ni contenido de archivos. Evitar duplicados ante reintentos o finalizaciones simultáneas.

Si se pierde la respuesta después de finalizar, el cliente vuelve a consultar el estado. Si ya está completada, continúa al panel. Si sigue pendiente, permite reintentar. Ante conflicto de edición se informa al usuario y se preserva su borrador local hasta que decida recargar o revisar los cambios.

### RF-08 · Migración y compatibilidad

Usar Alembic con cambios aditivos. Las empresas existentes quedan heredadas, incluidas las inactivas y archivadas. Conservar identidad, permisos, estado de actividad, archivo y datos económicos. No rellenar fecha o usuario de finalización como si hubieran validado el perfil.

Conservar las capacidades y acceso efectivo de empresas existentes mediante compatibilidad heredada. No asignarles un plan comercial inferido. La plataforma podrá registrar capacidades explícitas después de revisión. La migración no activa módulos nuevos ni revoca acceso existente por falta de catálogo. Una empresa archivada conserva las restricciones de acceso vigentes, incluso si su configuración figura como heredada.

Documentar respaldo, restauración, reversión y límites de pérdida de datos nuevos al revertir. Probar la migración y la reversión en PostgreSQL aislado. El alta y sus datos de catálogo deben quedar confirmados conjuntamente o revertirse ante un fallo. No ejecutar migraciones en producción dentro de esta SPEC.

## 4. Criterios de aceptación

| ID | Escenario | Resultado esperado |
|---|---|---|
| PA-01 | Alta con administrador | Empresa pendiente, administrador asignado y plataforma vuelve a su listado. |
| PA-02 | Alta sin administrador | Pendiente y aviso visible para plataforma; puede asignarse un administrador autorizado. |
| PA-03 | Primer ingreso con permiso de edición | Redirección a `/companies` con datos de su empresa. |
| PA-04 | Recarga, enlace a `/setup` o ruta de negocio pendiente | Se aplica el estado del servidor sin bucles; la ruta de negocio no permite operar. |
| PA-05 | Usuario sin permiso o inactivo | No finaliza ni modifica; el usuario inactivo no accede a operaciones protegidas. |
| PA-06 | Guardado parcial | Solo cambian los campos enviados y el estado sigue pendiente. |
| PA-07 | Falta IVA o campo obligatorio | Finalización devuelve 422 con campos pendientes y no cambia el estado. |
| PA-08 | Perfil completo y finalización | Se registra un evento, se abre el panel y el siguiente ingreso navega normalmente. |
| PA-09 | Básico, Pro, Básico + Taller y Pro + Taller | Cada combinación refleja RF-04 y el servidor rechaza capacidades no contratadas. |
| PA-10 | Acceso a otra empresa | Usuario de empresa recibe 403 sin datos; plataforma autorizada solo administra en contexto explícito. |
| PA-11 | Finalización concurrente o respuesta perdida | Un cambio efectivo, una auditoría y recuperación del estado mediante consulta. |
| PA-12 | Dos ediciones o guardado y finalización concurrentes | Una versión obsoleta recibe 409 sin sobrescribir información. |
| PA-13 | Empresa heredada activa, inactiva o archivada | Conserva datos y restricciones anteriores, sin redirección inesperada. |
| PA-14 | Cambio de capacidades o revisión posterior | Se audita la solicitud, se muestran requisitos nuevos y se conserva el acceso general permitido. |
| PA-15 | Finalización o migración sin operación económica | Conteos y saldos de inventario, cajas, bancos y asientos no cambian. |
| PA-16 | Falla de red, logo o consulta de estado | Se informa la falla, se preservan los datos guardados y se permite reintentar. |
| PA-17 | Cierre de sesión o cambio de empresa con petición pendiente | Se limpia el estado y se descarta la respuesta anterior. |
| PA-18 | Usuario sin empresa o empresa archivada | No se selecciona otra empresa ni se eluden restricciones de archivo. |
| PA-19 | Fallo al crear datos de catálogo durante el alta | Se revierte el alta completa, sin empresa o administrador parcialmente creados. |
| PA-20 | Cambio de identidad tras finalizar | Se aplican permisos y restricciones vigentes, se conserva el histórico y se audita. |
| PA-21 | Cambio de permisos durante edición | El servidor rechaza el guardado o finalización si el permiso ya no existe. |

## 5. Plan y pruebas

1. Revisar contratos y consumidores existentes. Preparar migración, datos sintéticos de empresas nuevas y heredadas y prueba de restauración.
2. Implementar estado, capacidades y autorización con servicios de dominio. Probar validación, concurrencia, auditoría y reversión del alta.
3. Adaptar Vue, Vuex y el router. Probar navegación, permisos, formularios, errores y respuestas tardías.
4. Vincular cada PA a pruebas pytest o Vitest según corresponda. Ejecutar migración y pruebas de aislamiento y concurrencia en PostgreSQL aislado con rol sin bypass de RLS. SQLite no acredita RLS ni bloqueos de PostgreSQL.
5. Ejecutar `cd backend && pytest -q`, `pytest --cov=app --cov-report=term-missing` desde backend y `pnpm --dir frontend probar` desde la raíz. Registrar resultados, cobertura y omisiones. La entrega requiere los criterios aprobados y la cobertura backend mínima del 80 %.

La revisión funcional del catálogo fiscal y las reglas de emisión corresponde al responsable competente antes de habilitar su uso real. Esta SPEC no certifica cumplimiento tributario ni autoriza cambios en producción.
