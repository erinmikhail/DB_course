import argparse
import json
import os
from pathlib import Path
from statistics import median

import psycopg

ROOT = Path(__file__).resolve().parents[1]
INDEXES = ("cars_class_status_idx", "rentals_car_history_idx", "rentals_client_history_idx")
QUERIES = {
    "Автопарк по классу": ("SELECT car_id, brand, model FROM cars "
                          "WHERE class_id=5 AND status='available' ORDER BY car_id LIMIT 40", ()),
    "История автомобиля": ("SELECT rental_id, start_date, total_price FROM rentals "
                           "WHERE car_id=%s AND status<>'cancelled' ORDER BY start_date DESC LIMIT 20", ("car",)),
    "История клиента": ("SELECT rental_id, start_date, total_price FROM rentals "
                       "WHERE client_id=%s AND status<>'cancelled' ORDER BY start_date DESC LIMIT 20", ("client",)),
}


def explain(connection, ids):
    results = {}
    for name, (statement, keys) in QUERIES.items():
        args = tuple(ids[key] for key in keys)
        plans = [
            connection.execute("EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + statement, args).fetchone()[0][0]
            for _ in range(6)
        ][1:]
        results[name] = {
            "milliseconds": round(median(p["Execution Time"] for p in plans), 3),
            "buffers": {key: plans[-1]["Plan"].get(key, 0) for key in ("Shared Hit Blocks", "Shared Read Blocks",
                                                                      "Local Hit Blocks", "Local Read Blocks")},
            "plan": plans[-1],
        }
    return results


def main():
    parser = argparse.ArgumentParser(description="Сравнить планы и время на отдельном наборе данных")
    parser.add_argument("--rows", type=int, default=105000)
    parser.add_argument("--output", type=Path, default=Path("benchmark-results.json"))
    args = parser.parse_args()
    if args.rows < 100000:
        parser.error("--rows должен быть не меньше 100000")

    with psycopg.connect(os.environ["BENCHMARK_DATABASE_URL"]) as connection:
        connection.execute("SET search_path = bask, pg_catalog")
        # Временные таблицы изолируют набор и измеряемые индексы от рабочего стенда.
        connection.execute("CREATE TEMP TABLE cars (LIKE bask.cars EXCLUDING DEFAULTS)")
        connection.execute("CREATE TEMP TABLE rentals (LIKE bask.rentals EXCLUDING DEFAULTS)")
        connection.execute("CREATE TEMP TABLE clients (LIKE bask.clients EXCLUDING DEFAULTS)")
        connection.execute("ALTER TABLE cars ALTER COLUMN car_id ADD GENERATED ALWAYS AS IDENTITY")
        connection.execute("ALTER TABLE rentals ALTER COLUMN rental_id ADD GENERATED ALWAYS AS IDENTITY")
        connection.execute("ALTER TABLE clients ALTER COLUMN client_id ADD GENERATED ALWAYS AS IDENTITY")
        connection.execute("ALTER TABLE rentals ALTER COLUMN penalty_per_day SET DEFAULT 1000")
        seed = (ROOT / "db/benchmark_seed.sql").read_text(encoding="utf-8")
        connection.execute("SELECT set_config('bask.benchmark_rows', %s, true)", (str(args.rows),))
        connection.execute(seed)
        connection.execute("ANALYZE cars; ANALYZE rentals; ANALYZE clients")
        ids = {
            "car": connection.execute("SELECT car_id FROM cars WHERE license_plate = 'PERF-501'").fetchone()[0],
            "client": connection.execute("SELECT client_id FROM clients WHERE email = 'client501@perf.example'").fetchone()[0],
        }
        before = explain(connection, ids)
        ddl = (ROOT / "db/07_indexes.sql").read_text(encoding="utf-8")
        for line in ddl.splitlines():
            if line.startswith("CREATE INDEX"):
                connection.execute(line)
        after = explain(connection, ids)
        version = connection.info.server_version
        count = connection.execute("SELECT count(*) FROM rentals").fetchone()[0]
        connection.rollback()
    args.output.write_text(json.dumps({"postgres_version": version, "rentals": count,
                                      "before": before, "after": after}, ensure_ascii=False, indent=2) + "\n",
                           encoding="utf-8")
    print(f"{count} договоров. Пять замеров после прогрева, медиана (мс).")
    for name in QUERIES:
        print(f"{name}: {before[name]['milliseconds']} -> {after[name]['milliseconds']}")


if __name__ == "__main__":
    main()
