import os
from collections.abc import Iterator
from pathlib import Path
from typing import Annotated

import psycopg
from dotenv import load_dotenv
from fastapi import Depends
from psycopg import sql
from psycopg.rows import dict_row

load_dotenv(Path(__file__).resolve().parents[1] / ".env")


class Repository:
    def __init__(self, connection: psycopg.Connection):
        self.connection = connection

    def one(self, statement, params=()):
        return self.connection.execute(statement, params).fetchone()

    def many(self, statement, params=()):
        return self.connection.execute(statement, params).fetchall()

    def page(self, table, order, filters, limit, offset):
        conditions = [part for part, _ in filters]
        values = [value for _, value in filters]
        where = sql.SQL(" WHERE ") + sql.SQL(" AND ").join(conditions) if conditions else sql.SQL("")
        base = sql.SQL(" FROM {}").format(sql.Identifier(table)) + where
        count = self.one(sql.SQL("SELECT count(*) AS total") + base, values)
        rows = self.many(sql.SQL("SELECT *") + base + sql.SQL(" ORDER BY {} LIMIT %s OFFSET %s").format(order),
                         [*values, limit, offset])
        return {"items": rows, "total": count["total"], "limit": limit, "offset": offset}

    def insert(self, table, data):
        statement = sql.SQL("INSERT INTO {} ({}) VALUES ({}) RETURNING *").format(
            sql.Identifier(table), sql.SQL(", ").join(map(sql.Identifier, data)),
            sql.SQL(", ").join(sql.Placeholder() for _ in data))
        return self.one(statement, list(data.values()))

    def change(self, table, key, item_id, data=None):
        target = sql.SQL("{} WHERE {} = %s RETURNING *").format(sql.Identifier(table), sql.Identifier(key))
        if data is None:
            return self.one(sql.SQL("DELETE FROM ") + target, (item_id,))
        fields = sql.SQL(", ").join(sql.SQL("{} = %s").format(sql.Identifier(name)) for name in data)
        statement = sql.SQL("UPDATE {} SET {} WHERE {} = %s RETURNING *").format(
            sql.Identifier(table), fields, sql.Identifier(key))
        return self.one(statement, [*data.values(), item_id])


def open_repository() -> Iterator[Repository]:
    with psycopg.connect(
        host=os.getenv("DB_HOST", "127.0.0.1"), port=os.getenv("DB_PORT", "5432"),
        dbname=os.getenv("POSTGRES_DB", "bask_rentals"), user=os.getenv("APP_DB_USER", "bask_app"),
        password=os.environ["APP_DB_PASSWORD"], row_factory=dict_row, connect_timeout=5,
        options="-c search_path=bask,pg_catalog -c statement_timeout=15000",
    ) as connection:
        yield Repository(connection)


DB = Annotated[Repository, Depends(open_repository, scope="function")]
