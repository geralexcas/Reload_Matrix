"""Tests para el servicio de reparaciones: validacion de partner por empresa.

Cubre el fix del diagnostico DIAGNOSTICO_REPAIR_CLIENTE_NULO_2026-08-11.md
(Fase 3): los endpoints de creacion deben rechazar (400) un partner que no
pertenezca a la company_id de la orden, en lugar de crear una orden cruzada
que despues el tenant no puede ver (partner NULL).
"""
from app.models.sql.partners import Partner


def _make_partner(db_session, company_id, name="Cliente"):
    partner = Partner(
        name=name,
        company_id=company_id,
        is_active=True,
        partner_type="CUSTOMER",
    )
    db_session.add(partner)
    db_session.flush()
    return partner


class TestRepairOrderPartnerValidation:
    def test_simple_endpoint_rejects_partner_from_other_company(
        self, client, auth_headers, db_session, test_company, test_company_b
    ):
        """POST /api/v1/repair/simple/ con partner ajeno -> 400."""
        partner_other = _make_partner(db_session, company_id=test_company_b.id, name="Otra Empresa")

        response = client.post(
            "/api/v1/repair/simple/",
            json={
                "partner_id": partner_other.id,
                "issue_date": "2026-08-11T10:00:00",
                "problem_description": "Pantalla rota",
                "status": "RECEIVED",
            },
            params={"company_id": test_company.id},
            headers=auth_headers,
        )
        assert response.status_code == 400
        assert "cliente" in response.json()["detail"].lower()

    def test_base_endpoint_rejects_partner_from_other_company(
        self, client, auth_headers, db_session, test_company, test_company_b
    ):
        """POST /api/v1/repair/ (RepairOrderCreate) con partner ajeno -> 400."""
        partner_other = _make_partner(db_session, company_id=test_company_b.id, name="Otra Empresa")

        response = client.post(
            "/api/v1/repair/",
            json={
                "partner_id": partner_other.id,
                "issue_date": "2026-08-11T10:00:00",
                "problem_description": "Pantalla rota",
                "status": "RECEIVED",
            },
            params={"company_id": test_company.id},
            headers=auth_headers,
        )
        assert response.status_code == 400
        assert "cliente" in response.json()["detail"].lower()

    def test_with_items_endpoint_rejects_partner_from_other_company(
        self, client, auth_headers, db_session, test_company, test_company_b
    ):
        """POST /api/v1/repair/with-items/ con partner ajeno -> 400."""
        partner_other = _make_partner(db_session, company_id=test_company_b.id, name="Otra Empresa")

        response = client.post(
            "/api/v1/repair/with-items/",
            json={
                "partner_id": partner_other.id,
                "issue_date": "2026-08-11T10:00:00",
                "problem_description": "Pantalla rota",
                "status": "RECEIVED",
                "items": [
                    {
                        "description": "Cambio de pantalla",
                        "quantity": 1,
                        "unit_cost": "50000.00",
                        "line_total": "50000.00",
                    }
                ],
            },
            params={"company_id": test_company.id},
            headers=auth_headers,
        )
        assert response.status_code == 400
        assert "cliente" in response.json()["detail"].lower()

    def test_simple_endpoint_accepts_partner_from_same_company(
        self, client, auth_headers, db_session, test_company
    ):
        """POST /api/v1/repair/simple/ con partner propio -> 201."""
        partner = _make_partner(
            db_session, company_id=test_company.id, name="Cliente Propio"
        )

        response = client.post(
            "/api/v1/repair/simple/",
            json={
                "partner_id": partner.id,
                "issue_date": "2026-08-11T10:00:00",
                "problem_description": "Pantalla rota",
                "status": "RECEIVED",
            },
            params={"company_id": test_company.id},
            headers=auth_headers,
        )
        assert response.status_code == 201
        body = response.json()
        assert body["partner_id"] == partner.id
        assert body["partner"] is not None
        assert body["partner"]["name"] == "Cliente Propio"

    def test_base_endpoint_accepts_problem_description_field(
        self, client, auth_headers, db_session, test_company
    ):
        """Verifica que RepairOrderCreate usa problem_description (no description)."""
        partner = _make_partner(
            db_session, company_id=test_company.id, name="Cliente Base"
        )

        response = client.post(
            "/api/v1/repair/",
            json={
                "partner_id": partner.id,
                "issue_date": "2026-08-11T10:00:00",
                "problem_description": "Bateria no carga",
                "status": "RECEIVED",
            },
            params={"company_id": test_company.id},
            headers=auth_headers,
        )
        assert response.status_code == 201
        body = response.json()
        assert body["problem_description"] == "Bateria no carga"
        assert body["partner"]["name"] == "Cliente Base"
