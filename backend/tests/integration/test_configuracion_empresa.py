"""Aceptación de configuración inicial y aislamiento de empresa."""
from app.services.configuracion_empresa import digito_nit, validar_capacidades
from app.models.sql.user import User
from app.models.sql.audit import AuditLog

BASE = "/api/v1/companies"


def crear_empresa(client, plataforma, con_admin=True, capacidades=None):
    datos = {
        "name": "Empresa de prueba", "nit": "900333333", "dv": digito_nit("900333333"),
        "legal_representative": "Representante de prueba", "regimen": "COMUN",
        "fecha_inicio_actividades": "2026-01-01",
    }
    if capacidades is not None:
        datos["capacidades"] = capacidades
    if con_admin:
        datos["admin_user"] = {"email": "nuevo@example.com", "username": "nuevo_admin",
                               "password": "Prueba@1234", "full_name": "Administrador"}
    respuesta = client.post(BASE + "/", json=datos, headers=plataforma)
    assert respuesta.status_code == 201, respuesta.text
    return respuesta.json()["id"]


def ingresar(client):
    respuesta = client.post("/api/v1/auth/token", data={"username": "nuevo_admin", "password": "Prueba@1234"})
    assert respuesta.status_code == 200, respuesta.text
    return {"Authorization": "Bearer " + respuesta.json()["access_token"]}


def con_version(headers, version):
    return {**headers, "If-Match": f'"{version}"'}


def test_finaliza_con_digito_uno_cuando_el_residuo_es_uno(client, platform_admin_headers):
    # Ejemplo publicado en la Orden Administrativa 4 de 1989 de la DIAN.
    assert digito_nit("860324218") == "1"
    datos = {
        "name": "Empresa de prueba", "nit": "860324218", "dv": "1",
        "legal_representative": "Representante de prueba", "regimen": "COMUN",
        "fecha_inicio_actividades": "2026-01-01", "responsable_iva": False,
        "admin_user": {"email": "nuevo@example.com", "username": "nuevo_admin",
                       "password": "Prueba@1234", "full_name": "Administrador"},
    }
    alta = client.post(BASE + "/", json=datos, headers=platform_admin_headers)
    assert alta.status_code == 201, alta.text
    ruta = f"{BASE}/{alta.json()['id']}/configuracion-inicial"
    final = client.post(ruta + "/finalizar", headers=con_version(ingresar(client), 1))
    assert final.status_code == 200, final.text
    assert final.json()["estado"] == "completada"


def test_alta_finalizacion_y_operacion(client, platform_admin_headers, db_session):
    cid = crear_empresa(client, platform_admin_headers)
    cab = ingresar(client)
    ruta = f"{BASE}/{cid}/configuracion-inicial"
    perfil = client.get("/api/v1/users/me", headers=cab)
    assert perfil.json()["estado_configuracion"] == "pendiente"
    assert client.get(f"/api/v1/inventory/?company_id={cid}", headers=cab).status_code == 403
    inicial = client.get(ruta, headers=cab)
    assert inicial.status_code == 200
    assert inicial.headers["etag"] == '"1"'
    assert client.post(ruta + "/finalizar", headers=cab).status_code == 428
    invalida = client.post(ruta + "/finalizar", headers=con_version(cab, 1))
    assert invalida.status_code == 422 and "responsable_iva" in invalida.json()["detail"]
    guardado = client.patch(ruta, headers=con_version(cab, 1),
                            json={"datos": {"responsable_iva": False, "address": "Calle de prueba"}})
    assert guardado.status_code == 200 and guardado.json()["estado"] == "pendiente"
    assert client.patch(ruta, headers=con_version(cab, 1), json={"datos": {"phone": "123"}}).status_code == 409
    final = client.post(ruta + "/finalizar", headers=con_version(cab, 2))
    assert final.status_code == 200 and final.json()["estado"] == "completada"
    repetida = client.post(ruta + "/finalizar", headers=con_version(cab, 2))
    assert repetida.status_code == 200 and repetida.json()["version"] == final.json()["version"]
    assert client.get("/api/v1/users/me", headers=cab).json()["estado_configuracion"] == "completada"
    assert client.get(f"/api/v1/inventory/?company_id={cid}", headers=cab).status_code == 200
    eventos = db_session.query(AuditLog).filter_by(company_id=cid, entity_type="ConfiguracionEmpresa").all()
    assert len([e for e in eventos if '"finalizar"' in (e.new_values or "")]) == 1


def test_alta_sin_admin_y_acceso_ajeno(client, platform_admin_headers, auth_headers):
    cid = crear_empresa(client, platform_admin_headers, con_admin=False)
    ruta = f"{BASE}/{cid}/configuracion-inicial"
    assert client.get(ruta, headers=platform_admin_headers).status_code == 200
    empresas = client.get(BASE + "/", headers=platform_admin_headers).json()
    assert next(e for e in empresas if e["id"] == cid)["tiene_administrador"] is False
    assert client.get(ruta, headers=auth_headers).status_code == 403
    assert client.post(ruta + "/finalizar", headers=con_version(platform_admin_headers, 1)).status_code == 403


def test_capacidades_y_revision(client, platform_admin_headers):
    cid = crear_empresa(client, platform_admin_headers)
    cab = ingresar(client)
    ruta = f"{BASE}/{cid}/configuracion-inicial"
    client.patch(ruta, headers=con_version(cab, 1), json={"datos": {"responsable_iva": True}})
    final = client.post(ruta + "/finalizar", headers=con_version(cab, 2))
    assert final.status_code == 200
    assert client.get(f"/api/v1/repair/?company_id={cid}", headers=cab).status_code == 403
    cambio = client.put(f"{BASE}/{cid}/capacidades", headers=con_version(platform_admin_headers, 3),
                        json={"capacidades": ["inventario", "pos", "facturacion_basica", "taller"],
                              "motivo": "Contratación de taller"})
    assert cambio.status_code == 200 and cambio.json()["revision_solicitada"]
    assert client.get(f"/api/v1/repair/?company_id={cid}", headers=cab).status_code == 200
    assert client.put(f"{BASE}/{cid}/capacidades", headers=con_version(cab, 4),
                      json={"capacidades": ["inventario", "pos", "facturacion_basica"],
                            "motivo": "No autorizado"}).status_code == 403
    revisada = client.post(ruta + "/finalizar", headers=con_version(cab, 4))
    assert revisada.status_code == 200 and not revisada.json()["revision_solicitada"]


def test_usuario_inactivo_y_permiso_revocado(client, platform_admin_headers, db_session):
    cid = crear_empresa(client, platform_admin_headers)
    cab = ingresar(client)
    usuario = db_session.query(User).filter_by(company_id=cid).one()
    usuario.permissions = [p for p in usuario.permissions if p.name != "company:update"]
    db_session.commit()
    ruta = f"{BASE}/{cid}/configuracion-inicial"
    assert client.patch(ruta, headers=con_version(cab, 1), json={"datos": {"responsable_iva": True}}).status_code == 403
    usuario.is_active = False
    db_session.commit()
    assert client.get(ruta, headers=cab).status_code == 403


def test_heredada_no_se_bloquea_y_revision_no_crea_movimientos(client, auth_headers, test_company, db_session):
    ruta = f"{BASE}/{test_company.id}/configuracion-inicial"
    respuesta = client.get(ruta, headers=auth_headers)
    assert respuesta.json()["estado"] == "heredada"
    revision = client.post(ruta + "/solicitar-revision", headers=con_version(auth_headers, 1),
                           json={"motivo": "Revisión de datos"})
    assert revision.status_code == 200 and revision.json()["estado"] == "heredada"
    assert client.get(f"/api/v1/inventory/?company_id={test_company.id}", headers=auth_headers).status_code == 200


def test_identidad_y_contratos(client, platform_admin_headers):
    cid = crear_empresa(client, platform_admin_headers)
    cab = ingresar(client)
    ruta = f"{BASE}/{cid}/configuracion-inicial"
    assert client.patch(ruta, headers=con_version(cab, 1), json={"datos": {"estado": "completada"}}).status_code == 422
    assert client.patch(ruta, headers=con_version(cab, 1), json={"datos": {"dv": "2"}, "motivo": "Prueba"}).status_code == 422
    assert client.patch(ruta, headers=con_version(cab, 1), json={"datos": {"name": "Nuevo"}}).status_code == 422
    assert client.patch(ruta, headers=con_version(cab, 1),
                        json={"datos": {"name": "Nuevo"}, "motivo": "Corrección"}).status_code == 200
    assert client.put(f"{BASE}/{cid}/capacidades", headers=con_version(platform_admin_headers, 2),
                      json={"capacidades": ["taller"], "motivo": "Prueba"}).status_code == 422


def test_combinaciones():
    import pytest
    for extra in ([], ["contabilidad"], ["taller"], ["contabilidad", "taller"]):
        assert validar_capacidades(["inventario", "pos", "facturacion_basica"] + extra)
    with pytest.raises(ValueError):
        validar_capacidades(["inventario", "inventario", "pos", "facturacion_basica"])

def test_administrador_empresa_no_accede_respaldos_ni_permisos_ajenos(
    client, auth_headers, platform_admin_user
):
    assert client.get("/api/v1/admin/backups/", headers=auth_headers).status_code == 403
    ruta = f"/api/v1/admin/users/{platform_admin_user.id}/permissions/"
    assert client.get(ruta, headers=auth_headers).status_code == 404

def test_responsabilidad_iva_explicita_no_depende_del_regimen(db_session, test_company):
    from datetime import date
    import pytest
    from app.services.fiscal_rules import policy

    test_company.estado_configuracion = "completada"
    test_company.regimen = "COMUN"
    test_company.responsable_iva = False
    db_session.commit()
    assert policy(db_session, test_company.id, date(2026, 1, 1))["responsible"] is False
    test_company.responsable_iva = None
    db_session.commit()
    with pytest.raises(ValueError, match="responsabilidad de IVA"):
        policy(db_session, test_company.id, date(2026, 1, 1))
