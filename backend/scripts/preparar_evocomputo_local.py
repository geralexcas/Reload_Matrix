"""Prepara Evocomputo 2027 y su archivo 2026 en el Docker local."""

import argparse
import io
import json
import os
import secrets
import subprocess
import sys
import time
from contextlib import closing
from datetime import date, datetime, time as hora
from pathlib import Path
from zoneinfo import ZoneInfo

import psycopg2
from psycopg2 import sql

DOCKER = ["docker", "--host", "unix:///var/run/docker.sock"]
IMAGEN = "postgres:16"
CONTENEDOR = "reload-matrix-evocomputo-local"
VOLUMEN = "reload-matrix-evocomputo-local-datos"
OPERACION = "evocomputo_2027"
HISTORICO = "evocomputo_2026"
ROL_OPERACION = "evocomputo_operacion"
ROL_ARCHIVO = "evocomputo_consulta"
BACKEND = Path(__file__).resolve().parents[1]

EMPRESA = """
SELECT id, name, nit, dv, legal_representative, address, phone, email,
       regimen, fecha_inicio_actividades
FROM public.companies
WHERE lower(regexp_replace(name, '[^[:alnum:]]', '', 'g')) = 'evocomputo'
"""
ORDENES_2026 = """
SELECT o.*
FROM public.repair_orders o JOIN empresa e ON e.id = o.company_id
WHERE o.issue_date >= TIMESTAMPTZ '2026-01-01 00:00:00 America/Bogota'
  AND o.issue_date < TIMESTAMPTZ '2027-01-01 00:00:00 America/Bogota'
"""
CONSULTAS = {
    "ordenes": """
        SELECT o.id, o.order_number, o.issue_date, o.status, o.expected_delivery_date,
               o.actual_delivery_date, p.name, o.problem_description, o.diagnosis,
               o.service_notes, o.warranty_applied
        FROM seleccion o LEFT JOIN public.partners p
          ON p.id = o.partner_id AND p.company_id = o.company_id
        ORDER BY o.id
    """,
    "equipos": """
        SELECT i.id, i.repair_order_id, i.description, i.serial_number, i.model,
               i.brand, i.issue_reported, i.warranty_status
        FROM public.repair_items i JOIN seleccion o ON o.id = i.repair_order_id
        ORDER BY i.id
    """,
    "garantias": """
        SELECT g.id, g.repair_order_id, g.warranty_type, g.start_date, g.end_date,
               g.status, g.description, g.terms_and_conditions, g.claim_date,
               g.claim_description, g.claim_resolution
        FROM public.warranties g JOIN seleccion o
          ON o.id = g.repair_order_id AND o.company_id = g.company_id
        ORDER BY g.id
    """,
}
ESQUEMA_ARCHIVO = """
CREATE TABLE empresa_archivada (
    id_original integer PRIMARY KEY, nombre text NOT NULL, nit text NOT NULL, dv text NOT NULL
);
CREATE TABLE ordenes (
    id integer PRIMARY KEY, numero text NOT NULL, recepcion timestamptz NOT NULL,
    estado text, entrega_estimada timestamptz, entrega_real timestamptz,
    cliente text, problema text, diagnostico text, notas text, garantia_aplicada boolean
);
CREATE TABLE equipos (
    id integer PRIMARY KEY, orden_id integer NOT NULL REFERENCES ordenes(id),
    descripcion text, serie text, modelo text, marca text, falla text, garantia_estado text
);
CREATE TABLE garantias (
    id integer PRIMARY KEY, orden_id integer NOT NULL REFERENCES ordenes(id),
    tipo text, inicio timestamptz, fin timestamptz, estado text, descripcion text,
    condiciones text, reclamacion_fecha timestamptz, reclamacion text, resolucion text
);
CREATE INDEX equipos_por_orden ON equipos (orden_id);
CREATE INDEX garantias_por_orden ON garantias (orden_id);
CREATE VIEW pendientes AS
SELECT * FROM ordenes
WHERE entrega_real IS NULL AND coalesce(estado, '') NOT IN ('DELIVERED', 'CANCELLED');
"""
TABLAS_VACIAS = (
    "products", "inventory_movements", "bank_accounts", "cash_accounts",
    "treasury_transactions", "journal_entries", "journal_entry_lines", "invoices",
    "purchases", "wallets", "repair_orders",
)


def docker(*args, **opciones):
    return subprocess.run([*DOCKER, *args], check=True, **opciones)


def esperar(nombre):
    for _ in range(45):
        resultado = subprocess.run(
            [*DOCKER, "exec", nombre, "pg_isready", "-h", "127.0.0.1", "-U", "postgres"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        if resultado.returncode == 0:
            return
        time.sleep(1)
    raise RuntimeError("PostgreSQL local no respondió a tiempo")


def psql(nombre, consulta):
    return docker(
        "exec", nombre, "psql", "-X", "-A", "-t", "-v", "ON_ERROR_STOP=1",
        "-U", "postgres", "-d", "respaldo", "-c", consulta, capture_output=True, text=True,
    ).stdout


def url(rol, password, puerto, base):
    return f"postgresql://{rol}:{password}@127.0.0.1:{puerto}/{base}"


def crear_bases(puerto, admin, operacion, archivo):
    with closing(psycopg2.connect(url("postgres", admin, puerto, "postgres"))) as conexion:
        conexion.autocommit = True
        with conexion.cursor() as cursor:
            for nombre, clave in ((ROL_OPERACION, operacion), (ROL_ARCHIVO, archivo)):
                cursor.execute(
                    sql.SQL("CREATE ROLE {} LOGIN NOSUPERUSER NOBYPASSRLS PASSWORD %s")
                    .format(sql.Identifier(nombre)), (clave,)
                )
            cursor.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(OPERACION)))
            cursor.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(HISTORICO)))
            cursor.execute("REVOKE CONNECT ON DATABASE evocomputo_2027, evocomputo_2026 FROM PUBLIC")
            cursor.execute("GRANT CONNECT ON DATABASE evocomputo_2027 TO evocomputo_operacion")
            cursor.execute("GRANT CONNECT ON DATABASE evocomputo_2026 TO evocomputo_consulta")
            cursor.execute("ALTER DATABASE evocomputo_2026 SET default_transaction_read_only = on")


def cargar_archivo(origen, conexion_archivo, identidad):
    with psycopg2.connect(conexion_archivo) as conexion, conexion.cursor() as cursor:
        cursor.execute("SET TRANSACTION READ WRITE")
        cursor.execute(ESQUEMA_ARCHIVO)
        cursor.execute(
            "INSERT INTO empresa_archivada(id_original, nombre, nit, dv) VALUES (%s, %s, %s, %s)",
            tuple(identidad[k] for k in ("id", "name", "nit", "dv")),
        )
        for tabla, consulta in CONSULTAS.items():
            csv = psql(
                origen, f"COPY (WITH empresa AS ({EMPRESA}), seleccion AS ({ORDENES_2026}) "
                f"{consulta}) TO STDOUT WITH (FORMAT CSV)",
            )
            cursor.copy_expert(f"COPY {tabla} FROM STDIN WITH (FORMAT CSV)", io.StringIO(csv))
        cursor.execute("GRANT USAGE ON SCHEMA public TO evocomputo_consulta")
        cursor.execute("GRANT SELECT ON empresa_archivada, ordenes, equipos, garantias, pendientes TO evocomputo_consulta")
        cursor.execute("SELECT (SELECT count(*) FROM ordenes), (SELECT count(*) FROM equipos), "
                       "(SELECT count(*) FROM garantias), (SELECT count(*) FROM pendientes)")
        return cursor.fetchone()


def sembrar_operacion(conexion, secreto, datos, clave):
    os.environ.update(DATABASE_URL=conexion, SECRET_KEY=secreto)
    from app.core.database import SessionLocal
    from app.core.security import get_password_hash
    from app.core.tenant_context import current_tenant_id
    from app.models.sql.company import Company
    from app.models.sql.fiscal_period import FiscalPeriod
    from app.models.sql.user import User
    from app.services.accounting_service import AccountingService
    from app.services.permission_service import assign_role_permissions, seed_permissions

    campos = {k: v for k, v in datos.items() if k != "id"}
    campos["fecha_inicio_actividades"] = date.fromisoformat(campos["fecha_inicio_actividades"])
    with SessionLocal() as db:
        empresa = Company(**campos, is_active=True, is_trial=False)
        db.add(empresa)
        db.flush()
        token = current_tenant_id.set(empresa.id)
        try:
            bogota = ZoneInfo("America/Bogota")
            db.add(FiscalPeriod(
                company_id=empresa.id, start_date=datetime(2027, 1, 1, tzinfo=bogota),
                end_date=datetime.combine(date(2027, 12, 31), hora.max, bogota),
                is_closed=False,
            ))
            usuario = User(
                username="evocomputo2027", email="evocomputo2027@example.com",
                full_name="Administración local", hashed_password=get_password_hash(clave),
                role="ADMINISTRADOR", company_id=empresa.id, is_active=True, is_superuser=True,
            )
            db.add(usuario)
            db.flush()
            seed_permissions(db)
            assign_role_permissions(db, usuario)
            AccountingService(db).create_default_chart_of_accounts(empresa.id)
            db.commit()
        finally:
            current_tenant_id.reset(token)


def guardar_privado(directorio, nombre, contenido):
    with (directorio / nombre).open("x", encoding="utf-8") as archivo:
        archivo.write(contenido)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--respaldo", type=Path, required=True)
    parser.add_argument("--directorio-privado", type=Path, required=True)
    args = parser.parse_args()
    if not args.respaldo.is_file():
        parser.error("El respaldo indicado no existe")
    for clase, nombre in (("container", CONTENEDOR), ("volume", VOLUMEN)):
        existente = subprocess.run(
            [*DOCKER, clase, "inspect", nombre], stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        if existente.returncode == 0:
            raise RuntimeError(f"Ya existe {nombre}. Se conservará la instalación anterior")
    os.umask(0o077)
    args.directorio_privado.mkdir(mode=0o700, parents=True, exist_ok=False)
    carpeta = args.directorio_privado.resolve()
    clave_admin, clave_operacion, clave_archivo, clave_usuario, secreto = (
        secrets.token_hex(24) for _ in range(5)
    )
    guardar_privado(carpeta, "postgres.env", f"POSTGRES_PASSWORD={clave_admin}\n")
    origen = f"{CONTENEDOR}-origen-{secrets.token_hex(4)}"
    docker("run", "--rm", "-d", "--name", origen, "--network", "none",
           "-e", "POSTGRES_HOST_AUTH_METHOD=trust",
           "--tmpfs", "/var/lib/postgresql/data:rw", IMAGEN, stdout=subprocess.DEVNULL)
    try:
        esperar(origen)
        docker("exec", origen, "createdb", "-U", "postgres", "respaldo")
        with args.respaldo.open("rb") as respaldo:
            docker("exec", "-i", origen, "pg_restore", "--no-owner", "--no-privileges",
                   "--single-transaction", "--exit-on-error", "-U", "postgres", "-d", "respaldo",
                   stdin=respaldo)
        identidad = json.loads(psql(origen, f"SELECT coalesce(json_agg(e), '[]') FROM ({EMPRESA}) e"))
        if len(identidad) != 1:
            raise RuntimeError("El respaldo debe contener exactamente una ficha llamada Evocomputo")

        docker("run", "-d", "--name", CONTENEDOR, "--restart", "unless-stopped",
               "--env-file", str(carpeta / "postgres.env"), "-p", "127.0.0.1::5432",
               "-v", f"{VOLUMEN}:/var/lib/postgresql/data", IMAGEN, stdout=subprocess.DEVNULL)
        esperar(CONTENEDOR)
        publicado = docker("port", CONTENEDOR, "5432/tcp", capture_output=True, text=True).stdout.strip()
        puerto = int(publicado.removeprefix("127.0.0.1:"))
        crear_bases(puerto, clave_admin, clave_operacion, clave_archivo)
        conexion_admin = url("postgres", clave_admin, puerto, OPERACION)
        subprocess.run(
            [sys.executable, "-m", "alembic", "upgrade", "head"], cwd=BACKEND, check=True,
            env={**os.environ, "DATABASE_URL": conexion_admin, "SECRET_KEY": secreto,
                 "PYTHONPATH": str(BACKEND)},
        )
        with psycopg2.connect(conexion_admin) as conn, conn.cursor() as cur:
            cur.execute("GRANT USAGE ON SCHEMA public TO evocomputo_operacion")
            cur.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public "
                        "TO evocomputo_operacion")
            cur.execute("GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO evocomputo_operacion")
            cur.execute("REVOKE UPDATE, DELETE ON repair_historical_events FROM evocomputo_operacion")
        conexion_operacion = url(ROL_OPERACION, clave_operacion, puerto, OPERACION)
        sembrar_operacion(conexion_operacion, secreto, identidad[0], clave_usuario)
        conteos_archivo = cargar_archivo(
            origen, url("postgres", clave_admin, puerto, HISTORICO), identidad[0]
        )
        with psycopg2.connect(conexion_admin) as conn, conn.cursor() as cur:
            for tabla in TABLAS_VACIAS:
                cur.execute(sql.SQL("SELECT count(*) FROM {}").format(sql.Identifier(tabla)))
                if cur.fetchone() != (0,):
                    raise RuntimeError(f"La tabla nueva {tabla} no está vacía")
        conexion_lector = url(ROL_ARCHIVO, clave_archivo, puerto, HISTORICO)
        guardar_privado(carpeta, "operacion.env",
                        f"DATABASE_URL={conexion_operacion}\nSECRET_KEY={secreto}\nDIAN_ENVIRONMENT=test\n"
                        f"EVOCOMPUTO_ARCHIVO_URL={conexion_lector}\n")
        guardar_privado(carpeta, "acceso-operacion.txt",
                        f"Usuario local: evocomputo2027\nContraseña local: {clave_usuario}\n")
        clave_visor = secrets.token_hex(24)
        guardar_privado(carpeta, "acceso-archivo.txt",
                        f"Usuario local: consulta\nContraseña local: {clave_visor}\n")
        guardar_privado(carpeta, "archivo.env",
                        f"EVOCOMPUTO_ARCHIVO_URL={conexion_lector}\n"
                        f"EVOCOMPUTO_ARCHIVO_CLAVE={clave_visor}\n")
        guardar_privado(carpeta, "conteos.json", json.dumps(
            dict(zip(("ordenes", "equipos", "garantias", "pendientes"), conteos_archivo)),
            indent=2,
        ) + "\n")
        print(f"Bases verificadas en el puerto local {puerto}. Configuración privada en {carpeta}")
    finally:
        docker("stop", origen, stdout=subprocess.DEVNULL)


if __name__ == "__main__":
    main()
