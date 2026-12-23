SET search_path = bask, pg_catalog;

INSERT INTO clients (full_name, passport, driver_license, email, phone, birth_date)
Select (ARRAY['Александр','Мария','Илья','Анна','Михаил','Наталья'])[1+(i%6)]
            || ' ' || (ARRAY['Орлов','Петров','Морозов','Волков','Соколов','Лебедев','Ильин'])[1+((i/6)%7)]
            || ' (демо ' || i || ')',
        'ДЕМО П ' || i, 'ДЕМО В ' || i, 'client' || i || '@bask.example',
        '+7900' || lpad(i::TEXT, 7, '0'), DATE '1970-01-01' + (i*37 % 12000)
FROM generate_series(1, 400) AS n(i);

INSERT INTO cars (license_plate, brand, model, manufacture_year, class_id, status)
Select 'Д' || lpad(i::TEXT, 3, '0') || 'БК77',
        (ARRAY['Lada','Toyota','BMW','Nissan','Hyundai'])[cc.class_id],
        (ARRAY['Vesta','Camry','5 Series','X-Trail','Staria'])[cc.class_id],
        2018 + i%8, cc.class_id,
        case when i % 23 = 0 then 'retired' when i % 13 = 0 then 'maintenance' else 'available' end
FROM generate_series(1, 140) AS n(i)
Join car_classes AS cc ON cc.class_id = 1 + (i-1)%5;

INSERT INTO rentals (car_id, client_id, start_date, end_date, status, total_price,
                    actual_return_date, daily_price_at_rental, contract_details, created_at)
Select c.car_id, cl.client_id, dates.started, dates.started + (2+i%4), 'completed',
        cc.price_per_day * (2+i%4), dates.started + greatest(1, 2+i%4 + (i%5-2)), cc.price_per_day,
        jsonb_build_object('client', cl.full_name, 'passport', cl.passport, 'driver_license', cl.driver_license,
            'car', concat_ws(' ', c.brand, c.model), 'plate', c.license_plate, 'options', '[]'::jsonb),
        dates.started + TIME '10:00'
FROM generate_series(1, 360) AS n(i)
Join cars AS c ON c.license_plate = 'Д' || lpad((1+(i-1)%140)::TEXT, 3, '0') || 'БК77'
Join car_classes AS cc USING (class_id)
Join clients AS cl ON cl.email = 'client' || i || '@bask.example'
Cross Join LATERAL (Select local_day() - (8 + ((i-1)/140)*35 + (i%17)) AS started) AS dates;

INSERT INTO rental_returns (rental_id, is_serviceable, late_days, penalty_amount, created_at)
Select r.rental_id, true, greatest(r.actual_return_date-r.end_date, 0),
        greatest(r.actual_return_date-r.end_date, 0) * r.penalty_per_day, r.actual_return_date + TIME '16:00'
FROM rentals AS r Join clients AS cl USING (client_id)
Where cl.email LIKE '%@bask.example';

INSERT INTO payments (rental_id, payment_type, amount, created_at)
Select rental_id, 'initial', total_price, created_at
FROM rentals Join clients USING (client_id) Where email LIKE '%@bask.example';

INSERT INTO payments (rental_id, payment_type, amount, created_at)
Select r.rental_id, case when rr.late_days > 0 then 'additional' else 'refund' end,
        abs(r.actual_return_date - r.end_date) * r.daily_price_at_rental + rr.penalty_amount,
        rr.created_at
FROM rentals AS r Join rental_returns AS rr USING (rental_id)
Join clients AS cl USING (client_id)
Where cl.email LIKE '%@bask.example' AND r.actual_return_date <> r.end_date;


DO $$
DECLARE
    demo_id INTEGER;
BEGIN
    Select create_rental((Select car_id FROM cars
    Where license_plate = 'Д001БК77'),
        (Select min(client_id) FROM clients), local_day()+2, '{}'::JSONB) INTO demo_id;
    UPDATE rentals SET start_date = local_day()-5, end_date = local_day()-3,
        created_at = local_day()-5 + TIME '10:00'
        Where rental_id = demo_id;
    UPDATE payments SET created_at = local_day()-5 + TIME '10:00'
    Where rental_id = demo_id;
    PERFORM create_rental((Select car_id FROM cars
    Where license_plate = 'Д002БК77'),
        (Select max(client_id) FROM clients), local_day()+3, '{}'::JSONB);
END $$;

REFRESH MATERIALIZED VIEW monthly_revenue;
