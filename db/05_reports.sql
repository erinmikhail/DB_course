SET search_path = bask, pg_catalog;

CREATE VIEW fleet AS
Select c.*, cc.class_name, cc.price_per_day,
        case when c.status = 'maintenance' AND rr.is_serviceable = false
            then rr.condition_description end AS maintenance_note
FROM cars AS c Join car_classes AS cc USING (class_id)
Left Join LATERAL (
    Select rr.is_serviceable, rr.condition_description
    FROM rentals AS r Join rental_returns rr USING (rental_id)
    Where r.car_id = c.car_id Order By rr.return_id DESC LIMIT 1
) AS rr ON c.status = 'maintenance';

CREATE VIEW active_rentals AS
Select r.rental_id, r.client_id, r.car_id, c.license_plate, c.brand, c.model,
        cl.full_name, r.start_date, r.end_date, r.total_price,
        greatest(local_day() - r.end_date, 0) AS late_days
FROM rentals AS r Join cars AS c USING (car_id)
Join clients AS cl USING (client_id)
Where r.status = 'active';

CREATE VIEW contract_turnover AS
Select r.rental_id, c.class_id, cc.class_name, p.created_at::DATE AS payment_date,
        sum(case when p.payment_type = 'refund' then -p.amount else p.amount end) AS net_amount
FROM payments AS p Join rentals AS r USING (rental_id)
Join cars AS c USING (car_id) Join car_classes AS cc USING (class_id)
Group By r.rental_id, c.class_id, cc.class_name, p.created_at::DATE;

CREATE MATERIALIZED VIEW monthly_revenue AS
Select date_trunc('month', payment_date)::DATE AS month, class_id,
        max(class_name) AS class_name, sum(net_amount) AS net_amount
FROM contract_turnover Group By 1, 2;

CREATE UNIQUE INDEX monthly_revenue_key ON monthly_revenue (month, class_id);

CREATE FUNCTION refresh_monthly_revenue() RETURNS void
LANGUAGE sql SECURITY DEFINER SET search_path = bask, pg_catalog AS $$
    REFRESH MATERIALIZED VIEW CONCURRENTLY monthly_revenue
$$;

CREATE VIEW report_overdue AS
Select * FROM active_rentals Where late_days > 0;

CREATE VIEW report_idle_fleet AS
Select c.car_id, c.brand, c.model, c.license_plate, cc.class_name
FROM cars AS c Join car_classes AS cc USING (class_id)
Where c.status = 'available' AND NOT EXISTS (
    Select 1 FROM rentals AS r Where r.car_id = c.car_id
        AND r.start_date >= local_day() - 30 AND r.status <> 'cancelled'
);

CREATE VIEW report_client_activity AS
Select cl.client_id, cl.full_name, count(r.rental_id) AS rentals_count, sum(r.total_price) AS booked
FROM clients AS cl Join rentals AS r USING (client_id)
Where r.status <> 'cancelled'
Group By cl.client_id HAVING count(r.rental_id) >= 2;

CREATE VIEW report_options AS
Select o.option_id, o.option_name, coalesce(sum(ro.quantity), 0) AS units,
        count(r.rental_id) AS rentals_count
FROM options AS o Left Join (
    rental_options AS ro Join rentals AS r
        ON r.rental_id = ro.rental_id AND r.status <> 'cancelled'
) ON ro.option_id = o.option_id
Group By o.option_id;

CREATE VIEW report_payment_balance AS
Select r.rental_id, r.status, r.total_price, coalesce(sum(t.net_amount), 0) AS net_amount
FROM rentals AS r Left Join contract_turnover AS t USING (rental_id)
Group By r.rental_id;

CREATE VIEW report_revenue_trend AS
With monthly AS (
    Select date_trunc('month', payment_date)::DATE AS month, class_id,
            max(class_name) AS class_name, sum(net_amount) AS revenue
    FROM contract_turnover Group By 1, 2
), comparison AS (
    Select *, lag(revenue) over (partition by class_id order by month) AS previous_recorded_month,
            rank() over (partition by month order by revenue DESC) AS class_rank
    FROM monthly
)
Select *, revenue - previous_recorded_month AS change FROM comparison;

CREATE VIEW report_utilization AS
With period AS (Select local_day() - 30 AS start_day, local_day() AS end_day),
occupied_days AS (
    Select r.car_id, count(DISTINCT r.start_date + d.day) AS used_days
    FROM rentals AS r Cross Join period AS p
    Cross Join LATERAL generate_series(greatest(0, p.start_day - r.start_date),
        least(p.end_day - r.start_date - 1, greatest(0,
                coalesce(r.actual_return_date, p.end_day) - r.start_date - 1))) AS d(day)
    Where r.status <> 'cancelled' AND r.start_date < p.end_day
        AND coalesce(r.actual_return_date, p.end_day) >= p.start_day
    Group By r.car_id
), by_class AS (
    Select cc.class_id, cc.class_name, count(c.car_id) AS cars_count,
            coalesce(sum(o.used_days), 0) AS rented_days
    FROM car_classes AS cc Join cars AS c USING (class_id)
    Left Join occupied_days AS o USING (car_id)
    Where c.status <> 'retired' Group By cc.class_id
), scored AS (
    Select *, round(100.0 * rented_days / (cars_count * 30), 2) AS utilization_pct FROM by_class
)
Select *, dense_rank() over (order by utilization_pct DESC) AS utilization_rank FROM scored;
