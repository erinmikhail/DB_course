import argparse
import csv
import os
from pathlib import Path

import psycopg
from pydantic import ValidationError

from app.models import CarInput

FIELDS = tuple(CarInput.model_fields)


def import_cars(connection, path):
    with connection.transaction():
        connection.execute("SET LOCAL search_path = bask, pg_catalog")
        connection.execute("""
            CREATE TEMP TABLE import_cars (
                line_no INTEGER NOT NULL, license_plate TEXT NOT NULL, brand TEXT NOT NULL,
                model TEXT NOT NULL, manufacture_year INTEGER NOT NULL, class_id INTEGER NOT NULL
            ) ON COMMIT DROP
        """)
        count = 0
        with path.open(encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream)
            if reader.fieldnames != list(FIELDS):
                raise ValueError(f"Ожидаются столбцы: {', '.join(FIELDS)}")
            with connection.cursor().copy(
                "COPY import_cars (line_no, license_plate, brand, model, manufacture_year, class_id) FROM STDIN"
            ) as copy:
                for row in reader:
                    try:
                        data = CarInput.model_validate(row)
                    except (ValidationError, TypeError) as error:
                        raise ValueError(f"Строка {reader.line_num}: {error}") from error
                    copy.write_row((reader.line_num, *(getattr(data, name) for name in FIELDS)))
                    count += 1
        errors = connection.execute("""
            SELECT i.line_no, CASE
                   WHEN cc.class_id IS NULL THEN 'неизвестный класс'
                   WHEN c.car_id IS NOT NULL THEN 'госномер уже есть в базе'
                   ELSE 'госномер повторяется в файле' END
            FROM import_cars i LEFT JOIN car_classes cc USING (class_id)
            LEFT JOIN cars c USING (license_plate)
            WHERE cc.class_id IS NULL OR c.car_id IS NOT NULL OR EXISTS (
                SELECT 1 FROM import_cars duplicate
                WHERE duplicate.license_plate = i.license_plate AND duplicate.line_no < i.line_no
            )
            ORDER BY i.line_no LIMIT 10
        """).fetchall()
        if errors:
            raise ValueError("; ".join(f"Строка {line}: {reason}" for line, reason in errors))
        connection.execute("""
            INSERT INTO cars (license_plate, brand, model, manufacture_year, class_id)
            SELECT license_plate, brand, model, manufacture_year, class_id
            FROM import_cars ORDER BY line_no
        """)
    return count


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("csv", type=Path)
    args = parser.parse_args()
    try:
        with psycopg.connect(os.environ["IMPORT_DATABASE_URL"]) as connection:
            count = import_cars(connection, args.csv)
    except (OSError, ValueError, psycopg.Error) as error:
        parser.exit(1, f"Импорт отменён. {error}\n")
    print(f"Добавлено автомобилей: {count}")


if __name__ == "__main__":
    main()
