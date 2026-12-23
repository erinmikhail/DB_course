import os
from pathlib import Path

import psycopg
import pytest


@pytest.fixture
def db():
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.fail("Задайте TEST_DATABASE_URL для отдельной тестовой базы")
    with psycopg.connect(url) as conn:
        conn.execute("SET search_path = bask, pg_catalog")
        yield conn
        conn.rollback()


def prepare(db):
    cls = db.execute("SELECT class_id FROM car_classes WHERE class_name = 'Эконом'").fetchone()[0]
    car = db.execute(
        "INSERT INTO cars(license_plate,brand,model,manufacture_year,class_id) "
        "VALUES ('ТЕСТ01','Lada','Vesta',2023,%s) RETURNING car_id", (cls,)
    ).fetchone()[0]
    client = db.execute("SELECT min(client_id) FROM clients").fetchone()[0]
    option = db.execute("SELECT option_id FROM options WHERE option_name = 'Детское кресло'").fetchone()[0]
    return car, client, option


def test_atomic_checkout_and_returns(db):
    car, client, option = prepare(db)
    with pytest.raises(psycopg.Error), db.transaction():
        db.execute("SELECT create_rental(%s,%s,local_day()+3,jsonb_build_object(%s::text,3))",
                   (car, client, option))
    assert db.execute("SELECT status FROM cars WHERE car_id=%s", (car,)).fetchone()[0] == "available"
    assert db.execute("SELECT count(*) FROM rentals WHERE car_id=%s", (car,)).fetchone()[0] == 0
    rent = db.execute("SELECT create_rental(%s,%s,local_day()+3,jsonb_build_object(%s::text,2))",
                      (car, client, option)).fetchone()[0]
    assert db.execute("SELECT total_price FROM rentals WHERE rental_id=%s", (rent,)).fetchone()[0] == 6300
    with pytest.raises(psycopg.Error), db.transaction():
        db.execute("SELECT create_rental(%s,%s,local_day()+1,'{}')", (car, client))
    db.execute("SELECT return_rental(%s,false,'Шина требует замены')", (rent,))
    assert db.execute("SELECT status FROM cars WHERE car_id=%s", (car,)).fetchone()[0] == "maintenance"
    assert dict(db.execute("SELECT payment_type,amount FROM payments WHERE rental_id=%s", (rent,))) == {
        "initial": 6300, "refund": 4200,
    }
    with pytest.raises(psycopg.Error), db.transaction():
        db.execute("SELECT return_rental(%s,true,'')", (rent,))
    db.execute("SELECT finish_maintenance(%s)", (car,))
    assert db.execute("SELECT status FROM cars WHERE car_id=%s", (car,)).fetchone()[0] == "available"
    assert db.execute("SELECT count(*) FROM audit_log WHERE table_name='rentals' AND record_id=%s",
                      (rent,)).fetchone()[0] >= 2

def test_late_return_uses_saved_tariffs(db):
    car, client, option = prepare(db)
    rent = db.execute("SELECT create_rental(%s,%s,local_day()+2,jsonb_build_object(%s::text,1))",
                      (car, client, option)).fetchone()[0]
    db.execute("UPDATE rentals SET start_date=local_day()-4,end_date=local_day()-2 WHERE rental_id=%s", (rent,))
    db.execute("UPDATE options SET price=900 WHERE option_id=%s", (option,))
    db.execute("UPDATE car_classes SET price_per_day=2100 WHERE class_name='Эконом'")
    db.execute("SELECT return_rental(%s,true,'')", (rent,))
    assert db.execute("SELECT late_days, penalty_amount FROM rental_returns WHERE rental_id=%s",
                      (rent,)).fetchone() == (2, 2000)
    assert db.execute("SELECT amount FROM payments WHERE rental_id=%s AND payment_type='additional'",
                      (rent,)).fetchone()[0] == 5600


def test_reports_on_control_data(db):
    car, client, option = prepare(db)
    before = db.execute("SELECT units FROM report_options WHERE option_id=%s", (option,)).fetchone()[0]
    assert db.execute("SELECT 1 FROM report_idle_fleet WHERE car_id=%s", (car,)).fetchone()
    rent = db.execute("SELECT create_rental(%s,%s,local_day()+3,jsonb_build_object(%s::text,2))",
                      (car, client, option)).fetchone()[0]
    assert db.execute("SELECT units FROM report_options WHERE option_id=%s", (option,)).fetchone()[0] == before + 2
    assert not db.execute("SELECT 1 FROM report_idle_fleet WHERE car_id=%s", (car,)).fetchone()
    assert db.execute("SELECT net_amount FROM report_payment_balance WHERE rental_id=%s",
                      (rent,)).fetchone()[0] == 6300
    assert not db.execute("SELECT 1 FROM report_overdue WHERE rental_id=%s", (rent,)).fetchone()
    db.execute("UPDATE rentals SET start_date=local_day()-5,end_date=local_day()-2 WHERE rental_id=%s", (rent,))
    assert db.execute("SELECT late_days FROM report_overdue WHERE rental_id=%s", (rent,)).fetchone()[0] == 2


def test_csv_import_rolls_back_on_invalid_row(db, tmp_path):
    from tools.import_cars import import_cars

    data = tmp_path / "cars.csv"
    header = "license_plate,brand,model,manufacture_year,class_id\n"
    data.write_text(header + "CSV-TST1,Lada,Vesta,2023,1\nCSV-TST2,Lada,Vesta,2023,9900\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Строка 3"):
        import_cars(db, data)
    assert not db.execute("SELECT 1 FROM cars WHERE license_plate='CSV-TST1'").fetchone()
    data.write_text(header + "CSV-TST1,Lada,Vesta,2023,1\n", encoding="utf-8")
    assert import_cars(db, data) == 1
    assert db.execute("SELECT status FROM cars WHERE license_plate='CSV-TST1'").fetchone()[0] == "available"


def test_concurrent_checkout():
    from concurrent.futures import ThreadPoolExecutor
    from time import monotonic, sleep
    from uuid import uuid4

    url = os.environ["TEST_DATABASE_URL"]
    plate = "T-" + uuid4().hex[:10]

    with psycopg.connect(url, autocommit=True) as setup:
        setup.execute("SET search_path = bask, pg_catalog")
        car = setup.execute("INSERT INTO cars(license_plate,brand,model,manufacture_year,class_id) "
                            "VALUES (%s,'Bask','Test',2023,1) RETURNING car_id", (plate,)).fetchone()[0]
        client = setup.execute("SELECT min(client_id) FROM clients").fetchone()[0]

        def checkout(connection):
            return connection.execute("SELECT bask.create_rental(%s,%s,bask.local_day()+2,'{}')",
                                      (car, client)).fetchone()[0]

        def concurrent_checkout():
            with psycopg.connect(url, application_name=plate, options="-c statement_timeout=6000") as rival:
                return checkout(rival)

        try:
            with ThreadPoolExecutor(max_workers=1) as pool, psycopg.connect(url) as first:
                rental_id = checkout(first)
                future = pool.submit(concurrent_checkout)
                deadline = monotonic() + 4
                while monotonic() < deadline:
                    blocked = setup.execute("SELECT 1 FROM pg_stat_activity WHERE application_name=%s "
                                            "AND cardinality(pg_blocking_pids(pid))>0", (plate,)).fetchone()
                    if blocked:
                        break
                    sleep(0.03)
                first.commit()
                assert blocked, "Второе подключение должно ждать блокировку автомобиля"
                with pytest.raises(psycopg.errors.RaiseException, match="уже недоступен"):
                    future.result()
            assert setup.execute("SELECT array_agg(rental_id) FROM rentals WHERE car_id=%s AND status='active'",
                                 (car,)).fetchone()[0] == [rental_id]
            assert setup.execute("SELECT count(*) FROM payments WHERE rental_id=%s", (rental_id,)).fetchone()[0] == 1
        finally:
            setup.execute("DELETE FROM payments WHERE rental_id IN (SELECT rental_id FROM rentals WHERE car_id=%s)", (car,))
            setup.execute("DELETE FROM rentals WHERE car_id=%s", (car,))
            setup.execute("DELETE FROM cars WHERE car_id=%s", (car,))
            setup.execute("DELETE FROM audit_log WHERE table_name='cars' AND record_id=%s", (car,))

def test_migration_preserves_laboratory_ids_and_charges(db):
    assert db.execute("SELECT array_agg(rental_id ORDER BY rental_id) FROM rentals WHERE rental_id <= 6"
                      ).fetchone()[0] == [1, 2, 3, 4, 5, 6]
    assert db.execute("SELECT c.license_plate, r.total_price, r.actual_return_date::text, p.amount "
                      "FROM rentals r JOIN cars c USING(car_id) JOIN payments p USING(rental_id) "
                      "WHERE r.rental_id=1 AND p.payment_type='initial'").fetchone() == (
                          "С789МН77", 12000, "2024-09-05", 12000)


def test_application_role_has_no_direct_finance_write():
    from app.db import open_repository

    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        for db in open_repository():
            db.connection.execute("UPDATE payments SET amount=amount WHERE false")

def test_quote_rejects_amount_outside_contract_range(db):
    car, _, _ = prepare(db)
    db.execute("UPDATE car_classes SET price_per_day=10000000 WHERE class_name='Эконом'")
    with pytest.raises(psycopg.errors.InvalidParameterValue, match="Стоимость превышает"):
        db.execute("SELECT * FROM price_rental(%s,local_day()+1000,'{}')", (car,))
