from datetime import date
from decimal import Decimal
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"
    role: str
    full_name: str


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class UserCreate(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=2)
    password: str = Field(min_length=8)
    role: str


class UserOut(ORMModel):
    id: int
    email: str
    full_name: str
    role: str
    is_active: bool


class MedicineCreate(BaseModel):
    name: str = Field(min_length=1)
    quantity: int = Field(default=0, ge=0)
    expiry_date: date
    mrp: Decimal = Field(default=Decimal("0"), ge=0)
    cost_price: Decimal = Field(default=Decimal("0"), ge=0)
    generic_name: Optional[str] = None
    strength: Optional[str] = None
    dosage_form: Optional[str] = None
    barcode: Optional[str] = None
    gst_percent: Decimal = Field(default=Decimal("0"), ge=0)
    reorder_level: int = Field(default=20, ge=0)
    batch_number: str = Field(default="LEGACY")


class MedicineOut(ORMModel):
    id: int
    name: str
    generic_name: Optional[str] = None
    barcode: Optional[str] = None
    quantity: int = 0
    status: str = "Active"
    expiry_date: Optional[date] = None
    mrp: Decimal
    cost_price: Decimal
    gst_percent: Decimal = Decimal("0")
    reorder_level: int = 20


class SaleCreate(BaseModel):
    medicine_id: int
    medicine_name: str = ""
    quantity: int = Field(gt=0)
    price: Decimal = Field(default=Decimal("0"), ge=0)


class BillingItem(BaseModel):
    medicine_id: int
    quantity: int = Field(gt=0)
    discount: Decimal = Field(default=Decimal("0"), ge=0)


class BillingCreate(BaseModel):
    items: List[BillingItem] = Field(min_length=1)
    customer_id: Optional[int] = None
    discount: Decimal = Field(default=Decimal("0"), ge=0)
    payment_method: str = "Cash"


class SaleOut(ORMModel):
    id: int
    invoice_number: str
    quantity: int = 0
    medicine_id: Optional[int] = None
    medicine_name: Optional[str] = None
    price: Decimal = Decimal("0")
    sale_date: date
    subtotal: Decimal
    discount: Decimal
    gst_amount: Decimal
    total_amount: Decimal
    payment_method: str


class PurchaseOrderCreate(BaseModel):
    medicine_id: Optional[int] = None
    medicine_name: str = ""
    quantity: int = Field(default=1, gt=0)
    supplier_id: Optional[int] = None
    batch_number: str = "DEFAULT"
    expiry_date: Optional[date] = None


class PurchaseOrderOut(ORMModel):
    id: int
    po_number: str
    order_date: date
    status: str
    medicine_id: Optional[int] = None
    medicine_name: Optional[str] = None
    quantity: int = 0


class RefundCreate(BaseModel):
    sale_id: int
    reason: str = Field(min_length=3)
    items: List[dict]


class DashboardResponse(BaseModel):
    sales_today: Decimal
    total_items_sold: int
    low_stock_count: int
    purchase_order_summary: dict
    recent_sales: List[SaleOut]
    purchase_today: Decimal
