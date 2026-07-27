# Deploy — Corrección Números de Reparación

El VPS ya está corriendo. Solo aplicar estos cambios.

## 1. Actualizar código

```bash
cd /opt/ventaspost
git pull origin master
```

## 2. Reconstruir backend

```bash
# Alias configurado en ~/.bashrc del VPS:
#   alias rebuild-prod='docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --build'
# NUNCA usar `docker compose up` solo en el VPS: mergea docker-compose.override.yml
# (dev) e inyecta POSTGRES_USER=user / appuser, sobreescribiendo agamenon y rompiendo RLS.
rebuild-prod backend
```

## 3. Ejecutar migración

```bash
# La migración crea el índice compuesto (company_id, order_number)
# y crea resoluciones REPAIR para las empresas que no la tengan.

# IMPORTANTE: el DDL de índices requiere superuser.
# agamenon es superuser con Bypass RLS (verificado con \du), puede ejecutar el DDL.
# Si en el futuro el backend migra a appuser (no superuser, RLS activa),
# los DDL deben correrse vía psql -U agamenon directo, no desde el backend.

# Verificación previa (opcional): saber en qué migración está la DB
docker compose exec backend alembic current

# DDL del índice (ejecutar antes de alembic upgrade head):
docker compose exec db psql -U agamenon -d business_db -c \
  "DROP INDEX IF EXISTS ix_repair_orders_order_number;"

docker compose exec db psql -U agamenon -d business_db -c \
  "CREATE UNIQUE INDEX uq_repair_orders_company_order_number \
   ON repair_orders (company_id, order_number);"

# Luego la migración (solo inserta las resoluciones REPAIR):
docker compose exec backend alembic upgrade head
```

## 4. Verificar

```bash
# Confirmar resoluciones REPAIR en todas las empresas
docker compose exec db psql -U agamenon -d business_db -c \
  "SELECT company_id, prefix, current_number FROM invoice_resolutions
   WHERE resolution_type = 'REPAIR' ORDER BY company_id;"

# Crear una orden de reparación desde la UI — debe asignar
# un número correcto (ej: REP-00000001 para empresas nuevas).
```

## Notas

- **No recrear el volumen `postgres_data`**: el VPS ya tiene datos en producción. La imagen `postgres:15` solo crea la DB si el volumen está vacío.
- **Rollback** (si un deploy falla): `git reset --hard <commit-bueno>` antes de volver a ejecutar este flujo. Ejemplo: `git reset --hard 20135f7`.
- **Permisos**: `agamenon` es superuser con Bypass RLS (verificado vía `\du` en el contenedor `db`), por eso el DDL de índices funciona. Si en el futuro el backend migra a `appuser` (no superuser, RLS activa), los DDL deben correrse vía `psql -U agamenon` directo, no desde el backend.

## Archivos modificados

- `backend/alembic/versions/d8e9f0a1b2c3_repair_order_number_unique_per_company.py` — migración
- `backend/app/api/v1/routers/company.py` — semilla de resolución REPAIR al crear empresa
- `backend/app/services/repair_service.py` — `generate_repair_number` robusto con MAX()
