"""Ensayo optativo sobre un clon desechable del respaldo de VentasPos.

Ejecutar con PROBAR_DOBLE_COBRO_PG=1 y DATABASE_URL apuntando al clon
ventaspos_doble_cobro_pytest. La prueba conserva allí las filas para inspección.
"""

import asyncio
import os
from decimal import Decimal
from threading import Barrier
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import event, text

from app.core.database import SessionLocal, engine
from app.core.security import create_access_token
from app.main import app
from app.models.sql.repair import RepairItem, RepairOrder


MONTO = Decimal("10000.00")


@pytest.mark.skipif(os.getenv("PROBAR_DOBLE_COBRO_PG") != "1",
                    reason="Requiere un clon PostgreSQL desechable del respaldo")
def test_dos_solicitudes_de_taller_registran_un_solo_cobro():
    assert engine.dialect.name == "postgresql"
    with SessionLocal.begin() as sesion:
        assert sesion.scalar(text("SELECT current_database()")) == "ventaspos_doble_cobro_pytest"
        empresa = 1
        cliente = sesion.scalar(text("SELECT min(id) FROM partners WHERE company_id = :empresa"),
                                 {"empresa": empresa})
        caja = sesion.scalar(text("""
            SELECT min(id) FROM cash_accounts WHERE company_id = :empresa AND is_active
        """), {"empresa": empresa})
        repuesto = sesion.scalar(text("""
            SELECT id FROM products WHERE company_id = :empresa AND stock_level >= 2
            ORDER BY stock_level DESC, id LIMIT 1
        """), {"empresa": empresa})
        usuario = sesion.scalar(text("""
            SELECT username FROM users WHERE company_id IS NULL AND is_superuser AND is_active
            ORDER BY id LIMIT 1
        """))
        assert all((cliente, caja, repuesto, usuario))
        referencia = f"prueba-cobro-{uuid4().hex}"
        orden = RepairOrder(order_number=referencia, partner_id=cliente, company_id=empresa,
                            status="READY", warranty_applied=False, total_amount=MONTO,
                            total_parts_cost=MONTO)
        orden.items.append(RepairItem(description="Repuesto de prueba", product_id=repuesto,
                                      quantity=1, unit_cost=MONTO, line_total=MONTO))
        sesion.add(orden)
        sesion.flush()
        orden_id = orden.id
        token = create_access_token({"sub": usuario})

    datos = {"empresa": empresa, "orden": orden_id, "caja": caja, "repuesto": repuesto,
             "referencia": referencia}
    with engine.connect() as conexion:
        datos["ultima_factura"] = conexion.scalar(text("SELECT coalesce(max(id), 0) FROM invoices"))
        datos["ultima_salida"] = conexion.scalar(text("SELECT coalesce(max(id), 0) FROM inventory_movements"))
        saldo_inicial = conexion.scalar(text("SELECT current_balance FROM cash_accounts WHERE id = :caja"), datos)
        stock_inicial = conexion.scalar(text("SELECT stock_level FROM products WHERE id = :repuesto"), datos)

    barrera = Barrier(2, timeout=10)
    conexiones = set()

    def sincronizar(conexion, sentencia, *, antes):
        consulta = " ".join(sentencia.lower().split())
        if consulta.startswith("select") and " from repair_orders where " in consulta:
            # Una lectura bloqueante se sincroniza antes para permitir que una
            # solicitud entre primero. Sin bloqueo, ambas leen antes de avanzar.
            if antes == (" for update" in consulta):
                conexiones.add(conexion.connection.driver_connection.get_backend_pid())
                barrera.wait()

    def antes_de_leer(conexion, cursor, sentencia, parametros, contexto, multiples):
        sincronizar(conexion, sentencia, antes=True)

    def despues_de_leer(conexion, cursor, sentencia, parametros, contexto, multiples):
        sincronizar(conexion, sentencia, antes=False)

    async def cobrar():
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://prueba.local") as cliente_http:
            async def solicitud():
                return await cliente_http.post(
                    f"/api/v1/repair/{orden_id}/generate-invoice/",
                    params={"company_id": empresa},
                    headers={"Authorization": f"Bearer {token}"},
                    json={"is_paid": True, "payment_method": "CASH", "amount_paid": str(MONTO),
                          "payment_account_type": "CASH", "payment_account_id": caja,
                          "reference": referencia},
                )

            return await asyncio.wait_for(asyncio.gather(solicitud(), solicitud()), timeout=25)

    event.listen(engine, "before_cursor_execute", antes_de_leer)
    event.listen(engine, "after_cursor_execute", despues_de_leer)
    try:
        respuestas = asyncio.run(cobrar())
    finally:
        event.remove(engine, "after_cursor_execute", despues_de_leer)
        event.remove(engine, "before_cursor_execute", antes_de_leer)

    assert len(conexiones) == 2
    assert [respuesta.status_code for respuesta in respuestas] == [200, 200]
    with engine.connect() as conexion:
        facturas = conexion.execute(text("""
            SELECT id, total_amount, status FROM invoices
            WHERE company_id = :empresa AND id > :ultima_factura
        """), datos).all()
        pagos = conexion.scalars(text("""
            SELECT amount FROM treasury_transactions
            WHERE company_id = :empresa AND cash_account_id = :caja AND reference = :referencia
        """), datos).all()
        salidas = conexion.scalars(text("""
            SELECT quantity FROM inventory_movements WHERE company_id = :empresa
              AND product_id = :repuesto AND id > :ultima_salida
              AND lower(movement_type::text) = 'deduct'
        """), datos).all()
        vinculada = conexion.scalar(text("SELECT invoice_id FROM repair_orders WHERE id = :orden"), datos)
        saldo_final = conexion.scalar(text("SELECT current_balance FROM cash_accounts WHERE id = :caja"), datos)
        stock_final = conexion.scalar(text("SELECT stock_level FROM products WHERE id = :repuesto"), datos)

    assert facturas == [(vinculada, MONTO, "PAID")]
    assert [respuesta.json()["invoice_id"] for respuesta in respuestas] == [vinculada, vinculada]
    assert pagos == [MONTO]
    assert salidas == [1]
    assert saldo_final - saldo_inicial == MONTO
    assert stock_inicial - stock_final == 1
