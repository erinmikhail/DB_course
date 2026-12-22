SET search_path = bask, pg_catalog;
CREATE INDEX cars_class_status_idx ON cars (class_id, status, car_id);
CREATE INDEX rentals_car_history_idx ON rentals (car_id, start_date DESC) Where status <> 'cancelled';
CREATE INDEX rentals_client_history_idx ON rentals (client_id, start_date DESC) Where status <> 'cancelled';
