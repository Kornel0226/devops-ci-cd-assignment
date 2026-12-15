"""REST API végpontok és webes felület."""
import sqlite3

from flask import Blueprint, current_app, jsonify, render_template, request

from .db import get_db
from .inventory import ValidationError, apply_movement, is_low_stock, summarize, validate_product

bp = Blueprint("main", __name__)


def _to_dict(row):
    p = dict(row)
    p["low_stock"] = is_low_stock(p)
    return p


def _get_product(product_id):
    return get_db().execute("SELECT * FROM products WHERE id = ?", (product_id,)).fetchone()


@bp.errorhandler(ValidationError)
def _validation_error(err):
    return jsonify(error=str(err)), 400


@bp.get("/")
def index():
    return render_template("index.html", version=current_app.config["APP_VERSION"])


@bp.get("/health")
def health():
    get_db().execute("SELECT 1")
    return jsonify(status="ok")


@bp.get("/version")
def version():
    return jsonify(version=current_app.config["APP_VERSION"], commit=current_app.config["GIT_SHA"])


@bp.get("/api/products")
def list_products():
    rows = get_db().execute("SELECT * FROM products ORDER BY name").fetchall()
    return jsonify([_to_dict(r) for r in rows])


@bp.get("/api/products/<int:product_id>")
def get_product(product_id):
    row = _get_product(product_id)
    if row is None:
        return jsonify(error="A termék nem található."), 404
    return jsonify(_to_dict(row))


@bp.post("/api/products")
def create_product():
    data = validate_product(request.get_json(silent=True))
    db = get_db()
    try:
        cur = db.execute(
            "INSERT INTO products (name, quantity, unit_price, min_stock) VALUES (?, ?, ?, ?)",
            (data["name"], data["quantity"], data["unit_price"], data["min_stock"]),
        )
        db.commit()
    except sqlite3.IntegrityError:
        return jsonify(error=f"Már létezik '{data['name']}' nevű termék."), 409
    return jsonify(_to_dict(_get_product(cur.lastrowid))), 201


@bp.patch("/api/products/<int:product_id>")
def update_product(product_id):
    if _get_product(product_id) is None:
        return jsonify(error="A termék nem található."), 404
    data = validate_product(request.get_json(silent=True), partial=True)
    if not data:
        raise ValidationError("Nincs módosítandó mező.")
    db = get_db()
    assignments = ", ".join(f"{k} = ?" for k in data)
    try:
        db.execute(f"UPDATE products SET {assignments} WHERE id = ?", (*data.values(), product_id))
        db.commit()
    except sqlite3.IntegrityError:
        return jsonify(error="Már létezik ilyen nevű termék."), 409
    return jsonify(_to_dict(_get_product(product_id)))


@bp.post("/api/products/<int:product_id>/movements")
def stock_movement(product_id):
    row = _get_product(product_id)
    if row is None:
        return jsonify(error="A termék nem található."), 404
    body = request.get_json(silent=True) or {}
    new_qty = apply_movement(row["quantity"], body.get("delta"))
    db = get_db()
    db.execute("UPDATE products SET quantity = ? WHERE id = ?", (new_qty, product_id))
    db.commit()
    return jsonify(_to_dict(_get_product(product_id)))


@bp.delete("/api/products/<int:product_id>")
def delete_product(product_id):
    db = get_db()
    cur = db.execute("DELETE FROM products WHERE id = ?", (product_id,))
    db.commit()
    if cur.rowcount == 0:
        return jsonify(error="A termék nem található."), 404
    return "", 204


@bp.get("/api/stats")
def stats():
    rows = get_db().execute("SELECT * FROM products").fetchall()
    return jsonify(summarize(dict(r) for r in rows))
