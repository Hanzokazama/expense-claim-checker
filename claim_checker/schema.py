from typing import Literal, Optional

from pydantic import BaseModel, Field

Category = Literal["meals", "travel", "lodging", "office_supplies", "software", "other"]


class LineItem(BaseModel):
    description: str
    quantity: float = Field(description="Number of units. Use 1 if not stated.")
    unit_price: float
    amount: float = Field(description="Line total as printed on the document.")


class Receipt(BaseModel):
    vendor_name: str
    receipt_number: Optional[str] = None
    date: Optional[str] = Field(default=None, description="ISO date YYYY-MM-DD.")
    currency: Optional[str] = Field(default=None, description="ISO 4217 code, e.g. INR.")
    category: Category = Field(description="Best-fitting expense category.")
    line_items: list[LineItem]
    subtotal: Optional[float] = None
    tax: Optional[float] = None
    total: Optional[float] = None
