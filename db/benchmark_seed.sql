INSERT INTO clients (full_name, passport, driver_license, email, phone, birth_date)
Select 'Тестовый клиент ' || i, 'PERF-P-' || i, 'PERF-D-' || i,
        'client' || i || '@perf.example', '+7900' || lpad(i::TEXT,7,'0'), DATE '1989-01-01'
FROM generate_series(1,10000) AS n(i);

INSERT INTO cars (license_plate, brand, model, manufacture_year, class_id, status)
Select 'PERF-' || i, 'Bask', 'Test ' || i, 2017+i%8,
        case when i % 100 = 0 then 5 else 1+i%4 end,
        case when i % 11 = 0 then 'maintenance' else 'available' end
FROM generate_series(1,10000) AS n(i);

INSERT INTO rentals (car_id,client_id,start_date,end_date,status,total_price,
                    actual_return_date,daily_price_at_rental,contract_details,created_at)
Select c.car_id, cl.client_id, d.started, d.started+3, 'completed', cc.price_per_day*3,
        d.started+3, cc.price_per_day,
        jsonb_build_object('client',cl.full_name,'passport',cl.passport,'driver_license',cl.driver_license,
                            'car',c.model,'plate',c.license_plate,'options','[]'::jsonb), d.started + TIME '09:00'
FROM generate_series(1,current_setting('bask.benchmark_rows')::INTEGER) AS n(i)
Join cars AS c ON c.license_plate='PERF-' || (1+(i-1)%10000)
Join car_classes AS cc USING(class_id)
Join clients AS cl ON cl.email='client' || (1+(i*17%10000)) || '@perf.example'
Cross Join LATERAL (Select local_day() - (10 + ((i-1)/10000)*6 + i%5) AS started) AS d;
