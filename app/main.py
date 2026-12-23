from pathlib import Path

import psycopg
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import catalog, rentals, reports

WEB = Path(__file__).with_name("web")
app = FastAPI(title="Bask Rentals", version="1.0", description="Рабочее место сотрудника проката")
app.include_router(catalog.router)
app.include_router(rentals.router)
app.include_router(reports.router)
app.mount("/assets", StaticFiles(directory=WEB, check_dir=False), name="assets")


@app.exception_handler(psycopg.Error)
async def db_error(_request: Request, error: psycopg.Error):
    code = error.sqlstate
    messages = {
        "22003": (422, "Сумма превышает допустимый диапазон"),
        "23505": (409, "Запись с такими уникальными данными уже существует"),
        "23503": (409, "Запись связана с другими данными или указанная запись отсутствует"),
        "40001": (409, "Конфликт транзакций. Повторите операцию"),
        "40P01": (409, "Конфликт транзакций. Повторите операцию"),
        "57014": (503, "Истекло время операции. Повторите запрос"),
    }
    if code in ("P0001", "P0002", "22023"):
        status, message = {"P0001": 409, "P0002": 404, "22023": 422}[code], error.diag.message_primary
    elif code == "23514":
        status = 422
        message = (error.diag.message_primary if error.diag.constraint_name is None
                   else "Данные нарушают ограничение базы. Проверьте введённые значения")
    elif isinstance(error, psycopg.OperationalError) and code is None:
        status, message = 503, "База данных недоступна"
    else:
        status, message = messages.get(code, (500, "Ошибка при работе с базой данных"))
    return JSONResponse({"detail": message}, status_code=status)


@app.get("/", include_in_schema=False)
def fleet_page():
    return FileResponse(WEB / "index.html")


@app.get("/rental", include_in_schema=False)
def rental_page():
    return FileResponse(WEB / "rental.html")


@app.get("/return", include_in_schema=False)
def return_page():
    return FileResponse(WEB / "return.html")
