from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape

from fastapi import HTTPException
from psycopg.types.json import Jsonb
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from .db import Repository
from .models import QuoteInput, RentalInput, ReturnInput


def found(row):
    if row is None:
        raise HTTPException(404, "Запись не найдена")
    return row


class RentalService:
    def __init__(self, db: Repository):
        self.db = db

    def quote(self, data: QuoteInput):
        return self.db.one("SELECT * FROM price_rental(%s,%s,%s)",
                           (data.car_id, data.end_date, Jsonb(data.options)))

    def checkout(self, data: RentalInput):
        client_id = data.client_id
        if data.client is not None:
            client_id = self.db.insert("clients", data.client.model_dump())["client_id"]
        row = self.db.one("SELECT create_rental(%s,%s,%s,%s) AS rental_id",
                          (data.car_id, client_id, data.end_date, Jsonb(data.options)))
        return self.detail(row["rental_id"])

    def accept_return(self, rental_id: int, data: ReturnInput):
        self.db.one("SELECT return_rental(%s,%s,%s)", (rental_id, data.is_serviceable, data.condition_description))
        return self.detail(rental_id)

    def detail(self, rental_id: int):
        row = found(self.db.one("SELECT * FROM rentals WHERE rental_id=%s", (rental_id,)))
        row["payments"] = self.db.many("SELECT * FROM payments WHERE rental_id=%s ORDER BY payment_id", (rental_id,))
        row["return_record"] = self.db.one("SELECT * FROM rental_returns WHERE rental_id=%s", (rental_id,))
        return row


class ContractPDF:
    font = "ContractSans"

    @classmethod
    def render(cls, rental):
        if cls.font not in pdfmetrics.getRegisteredFontNames():
            candidates = [
                Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
                Path("C:/Windows/Fonts/arial.ttf"),
            ]
            font = next((path for path in candidates if path.is_file()), None)
            if font is None:
                raise RuntimeError("Установите DejaVu Sans для формирования договора")
            pdfmetrics.registerFont(TTFont(cls.font, str(font)))

        body = ParagraphStyle("Body", fontName=cls.font, fontSize=11, leading=17, alignment=TA_LEFT)
        title = ParagraphStyle("Title", parent=body, fontSize=20, leading=26, spaceAfter=22)
        details = rental["contract_details"]
        blocks = [Paragraph(f"Bask Rentals<br/>Договор аренды № {rental['rental_id']}", title)]
        lines = [
            ("Клиент", details["client"]),
            ("Паспорт", details["passport"]),
            ("Водительское удостоверение", details["driver_license"]),
            ("Автомобиль", f"{details['car']} · {details['plate']}"),
            ("Срок", f"{rental['start_date']:%d.%m.%Y} — {rental['end_date']:%d.%m.%Y}"),
            ("Тариф автомобиля", f"{rental['daily_price_at_rental']:.2f} ₽/сутки"),
        ]
        lines.extend((option["name"], f"{option['quantity']} шт. × {option['price']} ₽/сутки")
                     for option in details["options"])
        lines.append(("Стоимость при оформлении", f"{rental['total_price']:.2f} ₽"))
        table = Table([[Paragraph(escape(str(value)), body) for value in line] for line in lines],
                      colWidths=[200, 290], hAlign="LEFT")
        table.setStyle(TableStyle([("TOPPADDING", (0, 0), (-1, -1), 8),
                                   ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
                                   ("VALIGN", (0, 0), (-1, -1), "TOP"),
                                   ("LINEBELOW", (0, 0), (-1, -1), 0.4, colors.lightgrey)]))
        blocks.extend((table, Spacer(1, 21), Paragraph(
            f"При просрочке оплачиваются дополнительные сутки аренды и штраф "
            f"{rental['penalty_per_day']:.2f} ₽ за сутки просрочки.", body),
            Spacer(1, 28), Paragraph("Сотрудник __________________  Клиент __________________", body)))
        output = BytesIO()
        SimpleDocTemplate(output, pagesize=A4, leftMargin=52, rightMargin=52,
                          title=f"Bask Rentals · {rental['rental_id']}").build(blocks)
        return output.getvalue()
