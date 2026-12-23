from enum import StrEnum

from fastapi import APIRouter
from psycopg import sql

from .catalog import Limit, Offset
from .db import DB

router = APIRouter(prefix="/api/reports", tags=["Аналитика"])


class Report(StrEnum):
    fleet = "fleet"
    overdue = "overdue"
    idle_fleet = "idle_fleet"
    clients = "clients"
    options = "options"
    payment_balance = "payment_balance"
    revenue_trend = "revenue_trend"
    utilization = "utilization"
    monthly_revenue = "monthly_revenue"


REPORTS = {
    Report.fleet: ("fleet", "price_per_day, car_id"),
    Report.overdue: ("report_overdue", "late_days DESC, rental_id"),
    Report.idle_fleet: ("report_idle_fleet", "car_id"),
    Report.clients: ("report_client_activity", "rentals_count DESC, client_id"),
    Report.options: ("report_options", "units DESC, option_id"),
    Report.payment_balance: ("report_payment_balance", "rental_id DESC"),
    Report.revenue_trend: ("report_revenue_trend", "month DESC, class_rank, class_id"),
    Report.utilization: ("report_utilization", "utilization_rank, class_id"),
    Report.monthly_revenue: ("monthly_revenue", "month DESC, net_amount DESC, class_id"),
}


@router.get("/{report}")
def report_data(report: Report, db: DB, limit: Limit = 30, offset: Offset = 0):
    table, order = REPORTS[report]
    return db.page(table, sql.SQL(order), [], limit, offset)


@router.post("/monthly_revenue/refresh")
def refresh(db: DB):
    db.one("SELECT refresh_monthly_revenue()")
    return {"refreshed": True}
