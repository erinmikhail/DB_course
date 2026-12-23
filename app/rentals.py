from typing import Literal

from fastapi import APIRouter
from fastapi.responses import Response
from psycopg import sql

from .catalog import Limit, Offset, Search
from .db import DB
from .models import QuoteInput, RentalInput, ReturnInput
from .services import ContractPDF, RentalService

router = APIRouter(prefix="/api", tags=["Договоры"])


@router.get("/today")
def today(db: DB):
    return db.one("SELECT local_day() AS date")


@router.get("/rentals/active")
def active(db: DB, q: Search = "", sort: Literal["due", "recent"] = "due",
           limit: Limit = 20, offset: Offset = 0):
    filters = [(sql.SQL("concat_ws(' ',rental_id,license_plate,full_name) ILIKE %s"), f"%{q}%")] if q else []
    order = sql.SQL("end_date, rental_id") if sort == "due" else sql.SQL("rental_id DESC")
    return db.page("active_rentals", order, filters, limit, offset)


@router.post("/rentals/quote")
def quote(data: QuoteInput, db: DB):
    return RentalService(db).quote(data)


@router.post("/rentals", status_code=201)
def checkout(data: RentalInput, db: DB):
    return RentalService(db).checkout(data)


@router.get("/rentals/{rental_id}")
def detail(rental_id: int, db: DB):
    return RentalService(db).detail(rental_id)


@router.post("/rentals/{rental_id}/return")
def accept_return(rental_id: int, data: ReturnInput, db: DB):
    return RentalService(db).accept_return(rental_id, data)


@router.get("/rentals/{rental_id}/contract.pdf", response_class=Response,
            responses={200: {"content": {"application/pdf": {}}}})
def download(rental_id: int, db: DB):
    rental = RentalService(db).detail(rental_id)
    return Response(ContractPDF.render(rental), media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="rental-{rental_id}.pdf"'})
