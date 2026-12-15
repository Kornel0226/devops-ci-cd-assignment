"""Integrációs tesztek a REST API-ra."""


def test_health(client):
    res = client.get("/health")
    assert res.status_code == 200
    assert res.get_json() == {"status": "ok"}


def test_version(client):
    body = client.get("/version").get_json()
    assert "version" in body and "commit" in body


def test_index_page(client):
    res = client.get("/")
    assert res.status_code == 200
    assert "Raktárkezelő" in res.get_data(as_text=True)


def test_create_and_list(client, product):
    assert product["id"] > 0
    assert product["low_stock"] is False
    items = client.get("/api/products").get_json()
    assert [p["name"] for p in items] == ["Csavar M6"]


def test_create_duplicate_conflict(client, product):
    res = client.post("/api/products", json={"name": "Csavar M6", "quantity": 1, "unit_price": 1})
    assert res.status_code == 409


def test_create_invalid(client):
    res = client.post("/api/products", json={"name": "x", "quantity": -5, "unit_price": 1})
    assert res.status_code == 400
    assert "negatív" in res.get_json()["error"]


def test_get_missing(client):
    assert client.get("/api/products/999").status_code == 404


def test_update(client, product):
    res = client.patch(f"/api/products/{product['id']}", json={"unit_price": 15})
    assert res.status_code == 200
    assert res.get_json()["unit_price"] == 15.0


def test_movement_in_and_out(client, product):
    url = f"/api/products/{product['id']}/movements"
    assert client.post(url, json={"delta": 20}).get_json()["quantity"] == 120
    body = client.post(url, json={"delta": -105}).get_json()
    assert body["quantity"] == 15
    assert body["low_stock"] is True


def test_movement_insufficient_stock(client, product):
    res = client.post(f"/api/products/{product['id']}/movements", json={"delta": -101})
    assert res.status_code == 400
    assert client.get(f"/api/products/{product['id']}").get_json()["quantity"] == 100


def test_delete(client, product):
    assert client.delete(f"/api/products/{product['id']}").status_code == 204
    assert client.delete(f"/api/products/{product['id']}").status_code == 404


def test_stats(client, product):
    client.post("/api/products", json={"name": "Alátét", "quantity": 2, "unit_price": 5, "min_stock": 10})
    stats = client.get("/api/stats").get_json()
    assert stats == {
        "product_count": 2,
        "total_quantity": 102,
        "total_value": 1260.0,
        "low_stock": ["Alátét"],
    }
