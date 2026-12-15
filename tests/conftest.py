import pytest

from app import create_app


@pytest.fixture
def app(tmp_path):
    return create_app({"TESTING": True, "DATABASE": str(tmp_path / "test.db")})


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def product(client):
    res = client.post(
        "/api/products",
        json={"name": "Csavar M6", "quantity": 100, "unit_price": 12.5, "min_stock": 20},
    )
    return res.get_json()
