"""Tests PUT /users/me/password — change own password for any authenticated user."""


class TestChangeMyPassword:
    def test_change_password_success(self, client, auth_headers):
        resp = client.put(
            "/api/v1/users/me/password",
            json={
                "current_password": "Test@1234",
                "new_password": "NewPass@1234",
            },
            headers=auth_headers,
        )
        assert resp.status_code == 200

        # Old password no longer works, new one does.
        old = client.post(
            "/api/v1/auth/token",
            data={"username": "admin", "password": "Test@1234"},
        )
        assert old.status_code == 401

        new = client.post(
            "/api/v1/auth/token",
            data={"username": "admin", "password": "NewPass@1234"},
        )
        assert new.status_code == 200

    def test_change_password_wrong_current(self, client, auth_headers):
        resp = client.put(
            "/api/v1/users/me/password",
            json={
                "current_password": "Wrong@1234",
                "new_password": "NewPass@1234",
            },
            headers=auth_headers,
        )
        assert resp.status_code == 400
        assert resp.json()["detail"] == "Current password is incorrect"

    def test_change_password_weak_new(self, client, auth_headers):
        resp = client.put(
            "/api/v1/users/me/password",
            json={
                "current_password": "Test@1234",
                "new_password": "weak",
            },
            headers=auth_headers,
        )
        assert resp.status_code == 422

    def test_change_password_requires_auth(self, client):
        resp = client.put(
            "/api/v1/users/me/password",
            json={
                "current_password": "Test@1234",
                "new_password": "NewPass@1234",
            },
        )
        assert resp.status_code == 401
