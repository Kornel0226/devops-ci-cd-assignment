"""Üzleti logika: termékek validálása, készletmozgás, statisztika.

Szándékosan független a Flasktől, hogy egységtesztekkel könnyen ellenőrizhető legyen.
"""


class ValidationError(ValueError):
    """Hibás bemeneti adat."""


def validate_product(data, partial=False):
    """Ellenőrzi és normalizálja a termék adatait. Hibás adatnál ValidationError-t dob."""
    if not isinstance(data, dict):
        raise ValidationError("A kérés törzse JSON objektum kell legyen.")

    result = {}
    if "name" in data or not partial:
        name = str(data.get("name", "")).strip()
        if not name:
            raise ValidationError("A 'name' mező kötelező.")
        if len(name) > 100:
            raise ValidationError("A 'name' legfeljebb 100 karakter lehet.")
        result["name"] = name

    for field, cast, required in (
        ("quantity", int, True),
        ("unit_price", float, True),
        ("min_stock", int, False),
    ):
        if field not in data:
            if required and not partial:
                raise ValidationError(f"A '{field}' mező kötelező.")
            continue
        value = data[field]
        if isinstance(value, bool):
            raise ValidationError(f"A '{field}' mező szám kell legyen.")
        try:
            value = cast(value)
        except (TypeError, ValueError):
            raise ValidationError(f"A '{field}' mező szám kell legyen.") from None
        if value < 0:
            raise ValidationError(f"A '{field}' nem lehet negatív.")
        result[field] = value

    if not partial:
        result.setdefault("min_stock", 0)
    return result


def apply_movement(current_quantity, delta):
    """Készletmozgás (bevételezés: pozitív, kiadás: negatív). Új mennyiséget ad vissza."""
    if isinstance(delta, bool) or not isinstance(delta, int):
        raise ValidationError("A 'delta' egész szám kell legyen.")
    if delta == 0:
        raise ValidationError("A 'delta' nem lehet 0.")
    new_quantity = current_quantity + delta
    if new_quantity < 0:
        raise ValidationError(
            f"Nincs elegendő készlet (jelenleg {current_quantity}, kért kiadás {-delta})."
        )
    return new_quantity


def is_low_stock(product):
    return product["quantity"] <= product["min_stock"]


def summarize(products):
    """Raktárstatisztika: tételszám, darabszám, összérték, alacsony készletű termékek."""
    products = list(products)
    return {
        "product_count": len(products),
        "total_quantity": sum(p["quantity"] for p in products),
        "total_value": round(sum(p["quantity"] * p["unit_price"] for p in products), 2),
        "low_stock": sorted(p["name"] for p in products if is_low_stock(p)),
    }
