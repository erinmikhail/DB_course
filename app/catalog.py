from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query
from psycopg import sql

from .db import DB
from .models import CarInput, ClassInput, ClientInput, LimitInput, OptionInput
from .services import found

router = APIRouter(prefix="/api")
Limit = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0)]
Search = Annotated[str, Query(max_length=100)]


def add_catalog(path, table, key, model, search_column, source=None):
    collection = source or table

    def listing(db: DB, q: Search = "", sort: Literal["asc", "desc"] = "asc",
                limit: Limit = 30, offset: Offset = 0):
        filters = [(sql.SQL("{} ILIKE %s").format(sql.Identifier(search_column)), f"%{q}%")] if q else []
        order = sql.SQL("{} {}").format(sql.Identifier(key), sql.SQL(sort))
        return db.page(collection, order, filters, limit, offset)

    def detail(item_id: int, db: DB):
        query = sql.SQL("SELECT * FROM {} WHERE {}=%s").format(sql.Identifier(collection), sql.Identifier(key))
        return found(db.one(query, (item_id,)))

    def create(data, db: DB):
        return db.insert(table, data.model_dump())

    def update(item_id: int, data, db: DB):
        return found(db.change(table, key, item_id, data.model_dump()))

    def delete(item_id: int, db: DB):
        found(db.change(table, key, item_id))
        return {"deleted": item_id}

    create.__annotations__["data"] = model
    update.__annotations__["data"] = model
    tag = [path]
    url = f"/{path}"
    router.add_api_route(url, listing, methods=["GET"], tags=tag, name=f"list_{path}")
    router.add_api_route(url, create, methods=["POST"], tags=tag, name=f"create_{path}", status_code=201)
    router.add_api_route(url + "/{item_id}", detail, methods=["GET"], tags=tag, name=f"get_{path}")
    router.add_api_route(url + "/{item_id}", update, methods=["PUT"], tags=tag, name=f"update_{path}")
    router.add_api_route(url + "/{item_id}", delete, methods=["DELETE"], tags=tag, name=f"delete_{path}")


add_catalog("cars", "cars", "car_id", CarInput, "license_plate", "fleet")
add_catalog("clients", "clients", "client_id", ClientInput, "full_name")
add_catalog("classes", "car_classes", "class_id", ClassInput, "class_name")
add_catalog("options", "options", "option_id", OptionInput, "option_name")


@router.get("/fleet", tags=["Автопарк"])
def fleet(db: DB, q: Search = "", status: Literal["available", "rented", "maintenance", "retired"] | None = None,
          class_id: Annotated[int | None, Query(gt=0)] = None,
          sort: Literal["price", "name", "newest"] = "name", limit: Limit = 24, offset: Offset = 0):
    filters = []
    if q:
        filters.append((sql.SQL("concat_ws(' ',brand,model,license_plate) ILIKE %s"), f"%{q}%"))
    if status:
        filters.append((sql.SQL("status = %s"), status))
    if class_id:
        filters.append((sql.SQL("class_id = %s"), class_id))
    order = {"price": "price_per_day, car_id", "name": "brand, model, car_id",
             "newest": "manufacture_year DESC, car_id"}
    return db.page("fleet", sql.SQL(order[sort]), filters, limit, offset)


@router.post("/cars/{car_id}/finish-maintenance", tags=["Автопарк"])
def finish(car_id: int, db: DB):
    db.one("SELECT finish_maintenance(%s)", (car_id,))
    return db.one("SELECT * FROM fleet WHERE car_id=%s", (car_id,))


@router.get("/classes/{class_id}/options", tags=["Правила опций"])
def class_options(class_id: int, db: DB):
    return db.many("SELECT o.*, co.max_quantity FROM class_options co JOIN options o USING(option_id) "
                   "WHERE co.class_id=%s ORDER BY o.option_id", (class_id,))


@router.put("/classes/{class_id}/options/{option_id}", tags=["Правила опций"])
def set_limit(class_id: int, option_id: int, data: LimitInput, db: DB):
    return db.one("INSERT INTO class_options(class_id,option_id,max_quantity) VALUES (%s,%s,%s) "
                  "ON CONFLICT (class_id,option_id) DO UPDATE SET max_quantity=EXCLUDED.max_quantity RETURNING *",
                  (class_id, option_id, data.max_quantity))


@router.delete("/classes/{class_id}/options/{option_id}", tags=["Правила опций"])
def delete_limit(class_id: int, option_id: int, db: DB):
    row = db.one("DELETE FROM class_options WHERE class_id=%s AND option_id=%s RETURNING option_id",
                 (class_id, option_id))
    if not row:
        raise HTTPException(404, "Правило опции не найдено")
    return {"deleted": option_id}

@router.get("/cars/{item_id}/history", tags=["Автопарк"])
def car_history(item_id: int, db: DB, limit: Limit = 30, offset: Offset = 0):
    found(db.one("SELECT 1 FROM cars WHERE car_id=%s", (item_id,)))
    return rental_history(db, "car_id", item_id, limit, offset)


@router.get("/clients/{item_id}/history", tags=["clients"])
def client_history(item_id: int, db: DB, limit: Limit = 30, offset: Offset = 0):
    found(db.one("SELECT 1 FROM clients WHERE client_id=%s", (item_id,)))
    return rental_history(db, "client_id", item_id, limit, offset)


def rental_history(db, key, item_id, limit, offset):
    where = sql.SQL(" FROM rentals WHERE {}=%s AND status<>'cancelled'").format(sql.Identifier(key))
    rows = db.many(sql.SQL("SELECT rental_id, start_date, total_price") + where
                   + sql.SQL(" ORDER BY start_date DESC, rental_id DESC LIMIT %s OFFSET %s"),
                   (item_id, limit, offset))
    total = db.one(sql.SQL("SELECT count(*) AS total") + where, (item_id,))["total"]
    return {"items": rows, "total": total, "limit": limit, "offset": offset}
