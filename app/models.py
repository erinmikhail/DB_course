from datetime import date
from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


Text50 = Annotated[str, Field(min_length=1, max_length=50)]
Money = Annotated[Decimal, Field(gt=0, max_digits=10, decimal_places=2)]
Quantity = Annotated[int, Field(gt=0, le=32767)]


class CarInput(Input):
    license_plate: str = Field(min_length=3, max_length=15)
    brand: Text50
    model: Text50
    manufacture_year: int = Field(ge=1990, le=2100)
    class_id: int = Field(gt=0)


class ClassInput(Input):
    class_name: Text50
    price_per_day: Money
    deposit_amount: Decimal = Field(default=Decimal("0"), ge=0, max_digits=10, decimal_places=2)
    description: str | None = Field(default=None, max_length=1000)


class ClientInput(Input):
    full_name: str = Field(min_length=2, max_length=150)
    passport: str = Field(min_length=3, max_length=20)
    driver_license: str = Field(min_length=3, max_length=20)
    email: str = Field(max_length=100, pattern=r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
    phone: str = Field(min_length=6, max_length=20, pattern=r"^[+0-9 ()-]+$")
    birth_date: date


class OptionInput(Input):
    option_name: str = Field(min_length=1, max_length=100)
    price: Money


class LimitInput(Input):
    max_quantity: Quantity


class QuoteInput(Input):
    car_id: int = Field(gt=0)
    end_date: date
    options: dict[int, Quantity] = Field(default_factory=dict)


class RentalInput(QuoteInput):
    client_id: int | None = Field(default=None, gt=0)
    client: ClientInput | None = None

    @model_validator(mode="after")
    def select_client(self):
        if (self.client_id is None) == (self.client is None):
            raise ValueError("Выберите существующего клиента или заполните данные нового")
        return self


class ReturnInput(Input):
    is_serviceable: bool
    condition_description: str = Field(default="", max_length=1000)
