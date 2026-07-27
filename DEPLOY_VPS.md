# Deploy — Corrección Números de Reparación

El VPS ya está corriendo. Solo aplicar estos cambios.

## 1. Actualizar código

```bash
cd /opt/Reload_Matrix
git pull origin main
```

## 2. Reconstruir backend

```bash
docker compose up -d --build backend
```

## 3. Ejecutar migración

```bash
# La migración crea el índice compuesto (company_id, order_number)
# y crea resoluciones REPAIR para las empresas que no la tengan.

# IMPORTANTE: el DDL de índices requiere superuser.
# Ejecutar primero:

docker compose exec db psql -U reload_user -d reload_matrix -c \
  "DROP INDEX IF EXISTS ix_repair_orders_order_number;"

docker compose exec db psql -U reload_user -d reload_matrix -c \
  "CREATE UNIQUE INDEX uq_repair_orders_company_order_number \
   ON repair_orders (company_id, order_number);"

# Luego la migración (solo inserta las resoluciones REPAIR):
docker compose exec backend alembic upgrade head
```

## 4. Verificar

```bash
# Confirmar resoluciones REPAIR en todas las empresas
docker compose exec db psql -U reload_user -d reload_matrix -c \
  "SELECT company_id, prefix, current_number FROM invoice_resolutions
   WHERE resolution_type = 'REPAIR' ORDER BY company_id;"

# Crear una orden de reparación desde la UI — debe asignar
# un número correcto (ej: REP-00000001 para empresas nuevas).
```

## Archivos modificados

- `backend/alembic/versions/d8e9f0a1b2c3_repair_order_number_unique_per_company.py` — migración
- `backend/app/api/v1/routers/company.py` — semilla de resolución REPAIR al crear empresa
- `backend/app/services/repair_service.py` — `generate_repair_number` robusto con MAX()
