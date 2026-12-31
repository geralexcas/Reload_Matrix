# Evocomputo 2027 y recepciones archivadas

La operación utiliza una sola base de datos, el mismo acceso de Ventaspost y dos registros de empresa. El registro anterior conserva sus órdenes y documentos. El NIT original queda en `company_archives`, mientras el campo operativo `companies.nit` queda vacío y la empresa se desactiva. La empresa nueva recibe el NIT real y un identificador interno distinto. No se crea otro NIT tributario ni se copian saldos.

## Antes de aplicar en producción

1. Tomar y verificar un respaldo actualizado de PostgreSQL y de los archivos subidos. Ensayar restauración y migración en una copia aislada.
2. Confirmar que la revisión actual de Alembic sea antecesora de `ac0011000008`. En la revisión del VPS del 31 de diciembre de 2026 se encontró `d8e9f0a1b2c3`. Verificar nuevamente antes del despliegue.
3. Confirmar el repositorio remoto y la rama en `/opt/ventaspost`, el estado del árbol Git y el nombre del proyecto Compose y sus volúmenes. Conservar el proxy y el dominio existentes. No eliminar volúmenes.
4. Publicar el commit de Reload_Matrix y actualizar la copia correspondiente en el VPS mediante `git fetch` y `git merge --ff-only` cuando coincidan el remoto y la rama. Si los repositorios divergen, detenerse y revisar la integración.
5. En una ventana de mantenimiento, detener las escrituras de la aplicación, construir las imágenes y ejecutar `alembic upgrade head` con el rol de migración. El rol operativo debe tener SELECT sobre `company_archives` y los permisos previstos para las tablas y secuencias nuevas de SPEC-001. Verificar el estado de salud antes de reabrir.

## Archivar el registro anterior

Ejecutar el script desde el backend actualizado, con conexión de migración autorizada y después del respaldo. La conexión se configura en el entorno privado. No incluir contraseñas en Git ni en el historial del terminal.

```bash
python -m scripts.archivar_empresa --empresa-id ID --nit NIT \
  --responsable "Nombre del responsable" --motivo "Corte operativo 2026"
```

Sustituir ID y NIT por los valores verificados. Este primer comando solo valida. Repetir el comando con `--confirmar` después de comprobar la identidad y el corte. El script bloquea el registro, conserva el NIT original, desactiva la empresa y libera el NIT operativo. Rechaza órdenes con fecha desde el 1 de enero de 2027 en Bogotá. No elimina documentos ni altera sus valores. Los usuarios de la empresa archivada pierden acceso operativo.

Crear después **Evocomputo 2027** desde el panel de administración con el NIT y dígito reales, un usuario con nombre único y el período 2027 abierto. Verificar inventario, caja, bancos y asientos antes de registrar operaciones. El alta puede crear el plan de cuentas y las resoluciones iniciales. Revisar configuración tributaria y facturación antes de emitir documentos.

## Consultar y atender recepciones

En la empresa nueva abrir **Reparación → Atenciones de órdenes 2026**. El sistema identifica el archivo por NIT y dígito, limita la consulta a órdenes del año 2026 y conserva los identificadores originales. Las entregas, garantías y reclamaciones nuevas se guardan en la empresa 2027. Las entregas parciales mantienen visibles los equipos pendientes.

Contrastar los pendientes con la custodia física. Verificar que Synapsis conserve su acceso y sus registros. No marcar T39 o T40 como completadas sin las conciliaciones y aprobaciones correspondientes.

## Recuperación

Si falla el despliegue antes del archivo, conservar el respaldo y detener el cambio. Después de archivar o de crear la empresa nueva, cualquier reversión requiere revisar las operaciones posteriores y la unicidad del NIT. La migración bloquea su reversión cuando hay archivos registrados. Preparar una recuperación supervisada a partir del respaldo, evitando sobrescribir operaciones recientes.
