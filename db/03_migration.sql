SET search_path = bask, pg_catalog;

CREATE FUNCTION local_day() RETURNS DATE
LANGUAGE sql STABLE AS $$
    Select (CURRENT_TIMESTAMP AT TIME ZONE 'Europe/Moscow')::DATE
$$;

ALTER TABLE rentals
    DROP CONSTRAINT rentals_client_id_fkey,
    ADD FOREIGN KEY (client_id) REFERENCES clients(client_id) ON DELETE RESTRICT,
    ADD COLUMN actual_return_date DATE,
    ADD COLUMN daily_price_at_rental NUMERIC(10,2),
    ADD COLUMN penalty_per_day NUMERIC(10,2) NOT NULL DEFAULT 1000 CHECK (penalty_per_day >= 0),
    ADD COLUMN contract_details JSONB;

ALTER TABLE rental_options ADD COLUMN price_at_rental NUMERIC(10,2);
UPDATE rental_options AS ro SET price_at_rental = o.price
FROM options AS o Where o.option_id = ro.option_id;
ALTER TABLE rental_options ALTER COLUMN price_at_rental SET NOT NULL,
    ADD CHECK (price_at_rental > 0);

UPDATE rentals AS r
SET daily_price_at_rental = cc.price_per_day,
    contract_details = jsonb_build_object('client', cl.full_name, 'passport', cl.passport,
        'driver_license', cl.driver_license, 'car', concat_ws(' ', c.brand, c.model),
        'plate', c.license_plate, 'options', COALESCE((
            Select jsonb_agg(jsonb_build_object('name', o.option_name,
                'quantity', ro.quantity, 'price', ro.price_at_rental)
                Order By ro.option_id)
            FROM rental_options ro Join options o USING (option_id)
            Where ro.rental_id = r.rental_id
        ), '[]'::jsonb))
FROM cars AS c Join car_classes AS cc USING (class_id), clients AS cl
Where c.car_id = r.car_id AND cl.client_id = r.client_id;

-- Для архивных договоров из ЛР № 1 применяем правило закрытия из ЛР № 2.
UPDATE rentals SET status = 'completed', actual_return_date = end_date
Where status = 'completed' OR (status = 'active' AND end_date < DATE '2025-01-01');

UPDATE cars AS c SET status = case when EXISTS (
    Select 1 FROM rentals AS r Where r.car_id = c.car_id AND r.status = 'active'
) then 'rented' else 'available' end
Where c.status IN ('available', 'rented');

ALTER TABLE rentals
    ALTER COLUMN daily_price_at_rental SET NOT NULL,
    ALTER COLUMN contract_details SET NOT NULL,
    ADD CHECK (daily_price_at_rental > 0),
    ADD CHECK (actual_return_date IS NULL OR actual_return_date >= start_date),
    ADD CHECK ((status = 'completed') = (actual_return_date IS NOT NULL));

CREATE TABLE class_options (
    class_id INTEGER REFERENCES car_classes ON DELETE CASCADE,
    option_id INTEGER REFERENCES options ON DELETE CASCADE,
    max_quantity SMALLINT NOT NULL CHECK (max_quantity > 0),
    PRIMARY KEY (class_id, option_id)
);

CREATE TABLE payments (
    payment_id SERIAL PRIMARY KEY,
    rental_id INTEGER NOT NULL REFERENCES rentals ON DELETE RESTRICT,
    payment_type VARCHAR(20) NOT NULL CHECK (payment_type IN ('initial', 'additional', 'refund')),
    amount NUMERIC(12,2) NOT NULL CHECK (amount > 0),
    created_at TIMESTAMP NOT NULL DEFAULT LOCALTIMESTAMP,
    UNIQUE (rental_id, payment_type)
);

CREATE TABLE rental_returns (
    return_id SERIAL PRIMARY KEY,
    rental_id INTEGER NOT NULL UNIQUE REFERENCES rentals ON DELETE RESTRICT,
    is_serviceable BOOLEAN NOT NULL,
    condition_description TEXT NOT NULL DEFAULT '',
    late_days INTEGER NOT NULL CHECK (late_days >= 0),
    penalty_amount NUMERIC(12,2) NOT NULL CHECK (penalty_amount >= 0),
    created_at TIMESTAMP NOT NULL DEFAULT LOCALTIMESTAMP
);

CREATE TABLE audit_log (
    audit_id BIGSERIAL PRIMARY KEY,
    table_name VARCHAR(50) NOT NULL,
    record_id INTEGER NOT NULL,
    operation VARCHAR(10) NOT NULL CHECK (operation IN ('INSERT', 'UPDATE', 'DELETE')),
    old_data JSONB,
    new_data JSONB,
    changed_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    changed_by TEXT NOT NULL DEFAULT SESSION_USER
);

INSERT INTO car_classes (class_name, price_per_day, deposit_amount, description)
VALUES ('Минивэн', 4500, 0, 'Автомобили для семейных поездок')
ON CONFLICT (class_name) DO NOTHING;
INSERT INTO options (option_name, price) VALUES ('Wi-Fi роутер', 150)
ON CONFLICT (option_name) DO NOTHING;

INSERT INTO class_options
Select cc.class_id, o.option_id,
        case when o.option_name = 'Детское кресло'
            then case when cc.class_name = 'Эконом' then 2 else 3 end
            else 1 end
FROM car_classes AS cc Cross Join options AS o
Where NOT (cc.class_name = 'Бизнес' AND o.option_name = 'Багажник на крышу');

-- Архивная первоначальная сумма переносится как есть, включая отличия от новых тарифов.
INSERT INTO payments (rental_id, payment_type, amount, created_at)
Select rental_id, 'initial', total_price, created_at
FROM rentals Where status <> 'cancelled' AND total_price > 0;

INSERT INTO rental_returns (rental_id, is_serviceable, condition_description, late_days,
                            penalty_amount, created_at)
Select rental_id, true, 'Перенесено из лабораторной базы. Состояние не фиксировалось.',
        greatest(actual_return_date - end_date, 0),
        greatest(actual_return_date - end_date, 0) * penalty_per_day,
        actual_return_date::TIMESTAMP
FROM rentals Where status = 'completed';

CREATE UNIQUE INDEX one_active_rental_per_car ON rentals (car_id)
Where status = 'active';
