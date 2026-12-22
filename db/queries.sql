Select * FROM bask.fleet Where status = 'available'
Order By price_per_day, car_id;
Select * FROM bask.report_overdue Order By late_days DESC, rental_id;
Select * FROM bask.report_idle_fleet Order By car_id;
Select * FROM bask.report_client_activity Order By rentals_count DESC, client_id;
Select * FROM bask.report_options Order By units DESC, option_id;
Select * FROM bask.report_payment_balance Order By rental_id DESC;
Select * FROM bask.report_revenue_trend Order By month DESC, class_rank, class_id;
Select * FROM bask.report_utilization Order By utilization_rank, class_id;

Select bask.refresh_monthly_revenue();
Select * FROM bask.monthly_revenue Order By month DESC, net_amount DESC;
