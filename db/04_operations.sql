SET search_path = bask, pg_catalog;

CREATE FUNCTION guard_car_status() RETURNS trigger
LANGUAGE plpgsql SET search_path = bask, pg_catalog AS $$
BEGIN
    IF (NEW.status = 'rented') <> EXISTS (
        Select 1 FROM rentals Where car_id = NEW.car_id AND status = 'active'
    ) THEN
        RAISE EXCEPTION 'Статус автомобиля не соответствует действующей аренде' USING ERRCODE = '23514';
    END IF;
    IF TG_OP = 'UPDATE' AND NEW.class_id <> OLD.class_id
        AND EXISTS (Select 1 FROM rentals Where car_id = OLD.car_id) THEN
        RAISE EXCEPTION 'Нельзя сменить класс автомобиля с историей аренды' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END $$;

CREATE TRIGGER car_status_guard BEFORE INSERT OR UPDATE OF status, class_id ON cars
FOR EACH ROW EXECUTE FUNCTION guard_car_status();

CREATE FUNCTION guard_rental_options() RETURNS trigger
LANGUAGE plpgsql SET search_path = bask, pg_catalog AS $$
DECLARE
    allowed SMALLINT;
BEGIN
    Select co.max_quantity INTO allowed
    FROM rentals AS r Join cars AS c USING (car_id)
    Join class_options AS co ON co.class_id = c.class_id AND co.option_id = NEW.option_id
    Where r.rental_id = NEW.rental_id FOR SHARE OF co;
    IF allowed IS NULL OR NEW.quantity > allowed THEN
        RAISE EXCEPTION 'Опция недоступна или превышен лимит количества' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END $$;

CREATE TRIGGER rental_options_guard BEFORE INSERT OR UPDATE OF rental_id, option_id, quantity ON rental_options
FOR EACH ROW EXECUTE FUNCTION guard_rental_options();

CREATE FUNCTION record_audit() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = bask, pg_catalog AS $$
DECLARE
    before_data JSONB := case when TG_OP <> 'INSERT' then to_jsonb(OLD) end;
    after_data JSONB := case when TG_OP <> 'DELETE' then to_jsonb(NEW) end;
BEGIN
    INSERT INTO audit_log(table_name, record_id, operation, old_data, new_data)
    VALUES (TG_TABLE_NAME, (coalesce(after_data, before_data)->>TG_ARGV[0])::INTEGER,
            TG_OP, before_data - 'contract_details', after_data - 'contract_details');
    RETURN NULL;
END $$;

CREATE TRIGGER audit_cars AFTER INSERT OR UPDATE OR DELETE ON cars
FOR EACH ROW EXECUTE FUNCTION record_audit('car_id');
CREATE TRIGGER audit_rentals AFTER INSERT OR UPDATE OR DELETE ON rentals
FOR EACH ROW EXECUTE FUNCTION record_audit('rental_id');

CREATE FUNCTION price_rental(p_car INTEGER, p_end DATE, p_options JSONB)
RETURNS TABLE (days INTEGER, car_rate NUMERIC, option_rate NUMERIC, total NUMERIC, details JSONB)
LANGUAGE plpgsql SET search_path = bask, pg_catalog AS $$
DECLARE calculated RECORD;
BEGIN
    IF p_end IS NULL OR p_end <= local_day() THEN
        RAISE EXCEPTION 'Выберите дату возврата позднее даты оформления' USING ERRCODE = '22023';
    END IF;
    IF p_options IS NULL OR jsonb_typeof(p_options) <> 'object' THEN
        RAISE EXCEPTION 'Передайте количество для каждой выбранной опции' USING ERRCODE = '22023';
    END IF;
    IF EXISTS (
        Select 1 FROM jsonb_each_text(p_options) AS x
        Left Join cars AS c ON c.car_id = p_car
        Left Join class_options AS co
            ON co.class_id = c.class_id AND co.option_id::TEXT = x.key
        Where co.option_id IS NULL OR x.value IS NULL
            OR case when x.value ~ '^[1-9][0-9]{0,4}$' then x.value::INTEGER > co.max_quantity else true end
    ) THEN
        RAISE EXCEPTION 'Опция недоступна или превышен лимит количества' USING ERRCODE = '23514';
    END IF;
    Select p_end - local_day() AS days, cc.price_per_day AS car_rate, opt.rate AS option_rate,
            (cc.price_per_day + opt.rate) * (p_end - local_day()) AS total, opt.items AS details
    INTO calculated
    FROM cars AS c Join car_classes AS cc USING (class_id)
    Cross Join LATERAL (
        Select coalesce(sum(o.price * x.value::INTEGER), 0) AS rate,
                coalesce(jsonb_agg(jsonb_build_object('name', o.option_name,
                    'quantity', x.value::INTEGER, 'price', o.price)
                    Order By o.option_id), '[]'::jsonb) AS items
        FROM jsonb_each_text(p_options) AS x Join options AS o
            ON o.option_id::TEXT = x.key
    ) AS opt
    Where c.car_id = p_car;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Автомобиль не найден' USING ERRCODE = 'P0002';
    END IF;
    IF calculated.total >= 10000000000 THEN
        RAISE EXCEPTION 'Стоимость превышает допустимую сумму договора' USING ERRCODE = '22023';
    END IF;
    RETURN QUERY Select calculated.days, calculated.car_rate, calculated.option_rate,
                        calculated.total, calculated.details;
END $$;

CREATE FUNCTION create_rental(p_car INTEGER, p_client INTEGER, p_end DATE, p_options JSONB)
RETURNS INTEGER LANGUAGE plpgsql SECURITY DEFINER SET search_path = bask, pg_catalog AS $$
DECLARE
    car cars%ROWTYPE;
    client clients%ROWTYPE;
    quote RECORD;
    new_id INTEGER;
BEGIN
    Select * INTO car FROM cars Where car_id = p_car FOR UPDATE;
    IF NOT FOUND THEN RAISE EXCEPTION 'Автомобиль не найден' USING ERRCODE = 'P0002'; END IF;
    IF car.status <> 'available' THEN
        RAISE EXCEPTION 'Автомобиль уже недоступен для аренды' USING ERRCODE = 'P0001';
    END IF;

    Select * INTO client FROM clients Where client_id = p_client FOR SHARE;
    IF NOT FOUND THEN RAISE EXCEPTION 'Клиент не найден' USING ERRCODE = 'P0002'; END IF;
    PERFORM 1 FROM car_classes Where class_id = car.class_id FOR SHARE;
    PERFORM 1 FROM options Where p_options ? option_id::TEXT
    Order By option_id FOR SHARE;
    PERFORM 1 FROM class_options Where class_id = car.class_id AND p_options ? option_id::TEXT
        Order By option_id FOR SHARE;

    Select * INTO quote FROM price_rental(p_car, p_end, p_options);
    INSERT INTO rentals (car_id, client_id, start_date, end_date, total_price,
                        daily_price_at_rental, contract_details)
    VALUES (p_car, p_client, local_day(), p_end, quote.total, quote.car_rate,
            jsonb_build_object('client', client.full_name, 'passport', client.passport,
                'driver_license', client.driver_license, 'car', concat_ws(' ', car.brand, car.model),
                'plate', car.license_plate, 'options', quote.details))
    RETURNING rental_id INTO new_id;

    INSERT INTO rental_options (rental_id, option_id, quantity, price_at_rental)
    Select new_id, o.option_id, opt.value::SMALLINT, o.price
    FROM jsonb_each_text(p_options) AS opt Join options AS o
        ON o.option_id::TEXT = opt.key;

    INSERT INTO payments (rental_id, payment_type, amount) VALUES (new_id, 'initial', quote.total);
    UPDATE cars SET status = 'rented' Where car_id = p_car;
    RETURN new_id;
END $$;

CREATE FUNCTION return_rental(p_rental INTEGER, p_serviceable BOOLEAN, p_description TEXT)
RETURNS INTEGER LANGUAGE plpgsql SECURITY DEFINER SET search_path = bask, pg_catalog AS $$
DECLARE
    contract rentals%ROWTYPE;
    return_date DATE := local_day();
    daily_total NUMERIC;
    late INTEGER;
    penalty NUMERIC;
    difference NUMERIC;
BEGIN
    Select * INTO contract FROM rentals Where rental_id = p_rental FOR UPDATE;
    IF NOT FOUND THEN RAISE EXCEPTION 'Договор не найден' USING ERRCODE = 'P0002'; END IF;
    IF contract.status <> 'active' THEN
        RAISE EXCEPTION 'Договор уже закрыт' USING ERRCODE = 'P0001';
    END IF;
    IF return_date < contract.start_date OR p_serviceable IS NULL
        OR (NOT p_serviceable AND btrim(coalesce(p_description, '')) = '') THEN
        RAISE EXCEPTION 'Проверьте дату и укажите причину передачи на обслуживание' USING ERRCODE = '22023';
    END IF;
    PERFORM 1 FROM cars Where car_id = contract.car_id FOR UPDATE;
    Select contract.daily_price_at_rental + coalesce(sum(quantity * price_at_rental), 0)
    INTO daily_total FROM rental_options Where rental_id = p_rental;

    late := greatest(return_date - contract.end_date, 0);
    penalty := late * contract.penalty_per_day;
    difference := case when late > 0 then late * daily_total + penalty else
        -least(contract.total_price, (contract.end_date - contract.start_date
            - greatest(return_date - contract.start_date, 1)) * daily_total) end;

    INSERT INTO rental_returns (rental_id, is_serviceable, condition_description, late_days, penalty_amount)
    VALUES (p_rental, p_serviceable, coalesce(p_description, ''), late, penalty);
    IF difference <> 0 THEN
        INSERT INTO payments (rental_id, payment_type, amount)
        VALUES (p_rental, case when difference > 0 then 'additional' else 'refund' end, abs(difference));
    END IF;

    UPDATE rentals SET status = 'completed', actual_return_date = return_date
    Where rental_id = p_rental;
    UPDATE cars SET status = case when p_serviceable then 'available' else 'maintenance' end
    Where car_id = contract.car_id;
    RETURN p_rental;
END $$;

CREATE FUNCTION finish_maintenance(p_car INTEGER) RETURNS INTEGER
LANGUAGE plpgsql SECURITY DEFINER SET search_path = bask, pg_catalog AS $$
BEGIN
    UPDATE cars SET status = 'available' Where car_id = p_car AND status = 'maintenance';
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Автомобиль не находится на обслуживании' USING ERRCODE = 'P0001';
    END IF;
    RETURN p_car;
END $$;
