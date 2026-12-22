\set ON_ERROR_STOP on
SET search_path = bask, pg_catalog;
REVOKE ALL ON SCHEMA bask FROM PUBLIC;
REVOKE ALL ON ALL FUNCTIONS IN SCHEMA bask FROM PUBLIC;

Select format('CREATE ROLE %I LOGIN PASSWORD %L', :'app_user', :'app_password')
Where NOT EXISTS (Select FROM pg_roles Where rolname = :'app_user') \gexec

GRANT USAGE ON SCHEMA bask TO :"app_user";
GRANT SELECT, INSERT, UPDATE, DELETE ON car_classes, clients, options, class_options TO :"app_user";
GRANT SELECT, INSERT, DELETE ON cars TO :"app_user";
GRANT UPDATE (license_plate, brand, model, manufacture_year, class_id) ON cars TO :"app_user";
GRANT USAGE ON SEQUENCE car_classes_class_id_seq, clients_client_id_seq, options_option_id_seq,
    cars_car_id_seq TO :"app_user";
GRANT SELECT ON rentals, rental_options, rental_returns, payments, fleet, active_rentals,
    report_overdue, report_idle_fleet, report_client_activity, report_options, report_payment_balance,
    report_revenue_trend, report_utilization, monthly_revenue TO :"app_user";
GRANT EXECUTE ON FUNCTION local_day(), create_rental(INTEGER, INTEGER, DATE, JSONB),
    price_rental(INTEGER, DATE, JSONB), return_rental(INTEGER, BOOLEAN, TEXT),
    finish_maintenance(INTEGER), refresh_monthly_revenue() TO :"app_user";
