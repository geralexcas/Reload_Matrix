import pytest

from app.core.database import url_para_sqlalchemy


@pytest.mark.parametrize(
    ("url", "esperada"),
    [
        (
            "postgresql://usuario:clave%40local@db:5432/contable?sslmode=require",
            "postgresql+psycopg2://usuario:clave%40local@db:5432/contable?sslmode=require",
        ),
        ("postgresql+psycopg2://db/contable", "postgresql+psycopg2://db/contable"),
        ("postgresql+psycopg://db/contable", "postgresql+psycopg://db/contable"),
        ("sqlite:///:memory:", "sqlite:///:memory:"),
    ],
)
def test_url_para_sqlalchemy_respeta_el_controlador_explicito(url, esperada):
    assert url_para_sqlalchemy(url) == esperada
