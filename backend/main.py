import os
import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import List, Optional

import bcrypt
from fastapi import Depends, FastAPI, HTTPException, Query, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError, jwt
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from database import Base, SessionLocal, engine
from models import (
    AuditLog,
    InventoryBatch,
    Medicine,
    PurchaseOrder,
    PurchaseOrderItem,
    Refund,
    RefundItem,
    Sale,
    SaleItem,
    StockTransaction,
    Supplier,
    User,
)
from schemas import (
    BillingCreate,
    DashboardResponse,
    LoginRequest,
    MedicineCreate,
    MedicineOut,
    PurchaseOrderCreate,
    PurchaseOrderOut,
    RefundCreate,
    SaleCreate,
    SaleOut,
    Token,
    UserCreate,
    UserOut,
)

SECRET_KEY = os.getenv("JWT_SECRET_KEY", "change-this-secret-in-production")
JWT_ALGORITHM = os.getenv("JWT_ALGORITHM", "HS256")
ACCESS_TOKEN_MINUTES = int(os.getenv("ACCESS_TOKEN_MINUTES", "480"))
ALLOWED_ORIGINS = [
    origin.strip()
    for origin in os.getenv("CORS_ORIGINS", "http://localhost:3000").split(",")
    if origin.strip()
]

security = HTTPBearer(auto_error=False)
app = FastAPI(
    title="Production Pharmacy Management API",
    version="2.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@app.on_event("startup")
def startup():
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        seed = db.query(User).first()
        if seed is None:
            admin_email = os.getenv("SEED_ADMIN_EMAIL")
            admin_password = os.getenv("SEED_ADMIN_PASSWORD")
            if admin_email and admin_password:
                db.add(User(
                    email=admin_email,
                    full_name="Administrator",
                    password_hash=hash_password(admin_password),
                    role="Admin",
                    is_active=True,
                ))
                db.commit()
    finally:
        db.close()


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


def verify_password(password: str, password_hash: str) -> bool:
    return bcrypt.checkpw(password.encode(), password_hash.encode())


def create_access_token(user: User) -> str:
    payload = {
        "sub": str(user.id),
        "email": user.email,
        "role": user.role,
        "exp": datetime.now(timezone.utc) + timedelta(minutes=ACCESS_TOKEN_MINUTES),
    }
    return jwt.encode(payload, SECRET_KEY, algorithm=JWT_ALGORITHM)


def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(security),
    db: Session = Depends(get_db),
) -> User:
    if credentials is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated")
    try:
        payload = jwt.decode(credentials.credentials, SECRET_KEY, algorithms=[JWT_ALGORITHM])
        user_id = int(payload["sub"])
    except (JWTError, KeyError, ValueError):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired token")
    user = db.get(User, user_id)
    if user is None or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Inactive or unknown user")
    return user


def require_roles(*roles: str):
    def dependency(user: User = Depends(get_current_user)):
        if user.role not in roles:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient permissions")
        return user
    return dependency


def add_audit(
    db: Session,
    user: Optional[User],
    action: str,
    entity_type: str,
    entity_id: Optional[int] = None,
    previous: Optional[dict] = None,
    new: Optional[dict] = None,
    request: Optional[Request] = None,
):
    db.add(AuditLog(
        user_id=user.id if user else None,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        previous_values=previous,
        new_values=new,
        request_method=request.method if request else None,
        request_path=str(request.url.path) if request else None,
        ip_address=request.client.host if request and request.client else None,
    ))


def calculate_status(quantity: int, expiry_date: Optional[date]) -> str:
    if expiry_date is not None and expiry_date < date.today():
        return "Expired"
    if quantity <= 0:
        return "Out of Stock"
    if quantity < 20:
        return "Low Stock"
    return "Active"


def medicine_quantity(db: Session, medicine_id: int) -> int:
    total = db.query(func.coalesce(func.sum(InventoryBatch.quantity), 0)).filter(
        InventoryBatch.medicine_id == medicine_id
    ).scalar()
    return int(total or 0)


def nearest_expiry(db: Session, medicine_id: int) -> Optional[date]:
    batch = db.query(InventoryBatch).filter(
        InventoryBatch.medicine_id == medicine_id,
        InventoryBatch.quantity > 0,
    ).order_by(InventoryBatch.expiry_date.asc()).first()
    return batch.expiry_date if batch else None


def serialize_medicine(db: Session, medicine: Medicine) -> dict:
    quantity = medicine_quantity(db, medicine.id)
    expiry = nearest_expiry(db, medicine.id)
    return {
        "id": medicine.id,
        "name": medicine.name,
        "generic_name": medicine.generic_name,
        "barcode": medicine.barcode,
        "quantity": quantity,
        "status": calculate_status(quantity, expiry),
        "expiry_date": expiry,
        "mrp": medicine.mrp,
        "cost_price": medicine.cost_price,
        "gst_percent": medicine.gst_percent,
        "reorder_level": medicine.reorder_level,
    }


@app.get("/health")
def health(db: Session = Depends(get_db)):
    db.execute(select(1))
    return {"status": "ok", "database": "connected"}


@app.post("/auth/register", response_model=UserOut, status_code=201)
def register(
    payload: UserCreate,
    request: Request,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("Admin")),
):
    if payload.role not in {"Admin", "Pharmacist", "Inventory Manager"}:
        raise HTTPException(status_code=400, detail="Invalid role")
    if db.query(User).filter(func.lower(User.email) == payload.email.lower()).first():
        raise HTTPException(status_code=409, detail="Email already registered")
    user = User(
        email=payload.email.lower(),
        full_name=payload.full_name,
        password_hash=hash_password(payload.password),
        role=payload.role,
        is_active=True,
    )
    db.add(user)
    db.flush()
    add_audit(db, actor, "REGISTER", "User", user.id, new={"email": user.email, "role": user.role}, request=request)
    db.commit()
    db.refresh(user)
    return user


@app.post("/auth/login", response_model=Token)
def login(payload: LoginRequest, request: Request, db: Session = Depends(get_db)):
    user = db.query(User).filter(func.lower(User.email) == payload.email.lower()).first()
    success = user is not None and user.is_active and verify_password(payload.password, user.password_hash)
    add_audit(
        db,
        user,
        "LOGIN_SUCCESS" if success else "LOGIN_FAILED",
        "User",
        user.id if user else None,
        request=request,
    )
    db.commit()
    if not success:
        raise HTTPException(status_code=401, detail="Invalid credentials")
    return Token(
        access_token=create_access_token(user),
        role=user.role,
        full_name=user.full_name,
    )


@app.get("/auth/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)):
    return user


@app.get("/users", response_model=List[UserOut])
def list_users(user: User = Depends(require_roles("Admin")), db: Session = Depends(get_db)):
    return db.query(User).order_by(User.full_name).all()


@app.patch("/users/{user_id}/role", response_model=UserOut)
def change_user_role(
    user_id: int,
    payload: dict,
    request: Request,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("Admin")),
):
    role = payload.get("role")
    if role not in {"Admin", "Pharmacist", "Inventory Manager"}:
        raise HTTPException(status_code=400, detail="Invalid role")
    target = db.get(User, user_id)
    if target is None:
        raise HTTPException(status_code=404, detail="User not found")
    previous_role = target.role
    target.role = role
    add_audit(db, actor, "USER_ROLE_CHANGED", "User", target.id, previous={"role": previous_role}, new={"role": role}, request=request)
    db.commit()
    db.refresh(target)
    return target


@app.post("/medicines", response_model=MedicineOut, status_code=201)
def add_medicine(
    med: MedicineCreate,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("Admin", "Inventory Manager")),
):
    if med.expiry_date <= date.today():
        raise HTTPException(status_code=400, detail="Expiry date must be in the future")
    medicine = db.query(Medicine).filter(func.lower(Medicine.name) == med.name.lower()).first()
    if medicine:
        batch = db.query(InventoryBatch).filter(
            InventoryBatch.medicine_id == medicine.id,
            InventoryBatch.batch_number == med.batch_number,
        ).first()
        if batch:
            batch.quantity += med.quantity
        else:
            db.add(InventoryBatch(
                medicine_id=medicine.id,
                batch_number=med.batch_number,
                expiry_date=med.expiry_date,
                quantity=med.quantity,
                purchase_price=med.cost_price,
            ))
        add_audit(db, user, "MEDICINE_STOCK_ADDED", "Medicine", medicine.id, new=med.model_dump(mode="json"), request=request)
        db.commit()
        db.refresh(medicine)
        return serialize_medicine(db, medicine)

    medicine = Medicine(
        name=med.name.strip(),
        generic_name=med.generic_name,
        strength=med.strength,
        dosage_form=med.dosage_form,
        barcode=med.barcode,
        mrp=med.mrp,
        cost_price=med.cost_price,
        gst_percent=med.gst_percent,
        reorder_level=med.reorder_level,
    )
    db.add(medicine)
    db.flush()
    db.add(InventoryBatch(
        medicine_id=medicine.id,
        batch_number=med.batch_number,
        expiry_date=med.expiry_date,
        quantity=med.quantity,
        purchase_price=med.cost_price,
    ))
    add_audit(db, user, "MEDICINE_CREATED", "Medicine", medicine.id, new=med.model_dump(mode="json"), request=request)
    db.commit()
    db.refresh(medicine)
    return serialize_medicine(db, medicine)


@app.get("/medicines", response_model=List[MedicineOut])
def get_medicines(
    search: Optional[str] = Query(None),
    status_filter: Optional[str] = Query(None, alias="status"),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    query = db.query(Medicine).filter(Medicine.is_active.is_(True))
    if search:
        query = query.filter(
            (Medicine.name.ilike(f"%{search}%"))
            | (Medicine.barcode.ilike(f"%{search}%"))
            | (Medicine.generic_name.ilike(f"%{search}%"))
        )
    medicines = []
    for medicine in query.order_by(Medicine.name).all():
        item = serialize_medicine(db, medicine)
        if status_filter is None or item["status"] == status_filter:
            medicines.append(item)
    return medicines


@app.put("/medicines/{med_id}", response_model=MedicineOut)
def update_medicine(
    med_id: int,
    med: MedicineCreate,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("Admin", "Inventory Manager")),
):
    medicine = db.get(Medicine, med_id)
    if medicine is None:
        raise HTTPException(status_code=404, detail="Medicine not found")
    previous = serialize_medicine(db, medicine)
    medicine.name = med.name.strip()
    medicine.generic_name = med.generic_name
    medicine.strength = med.strength
    medicine.dosage_form = med.dosage_form
    medicine.barcode = med.barcode
    medicine.mrp = med.mrp
    medicine.cost_price = med.cost_price
    medicine.gst_percent = med.gst_percent
    medicine.reorder_level = med.reorder_level
    add_audit(db, user, "MEDICINE_UPDATED", "Medicine", medicine.id, previous=previous, new=med.model_dump(mode="json"), request=request)
    db.commit()
    db.refresh(medicine)
    return serialize_medicine(db, medicine)


@app.delete("/medicines/{med_id}")
def delete_medicine(
    med_id: int,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("Admin")),
):
    medicine = db.get(Medicine, med_id)
    if medicine is None:
        raise HTTPException(status_code=404, detail="Medicine not found")
    previous = serialize_medicine(db, medicine)
    medicine.is_active = False
    add_audit(db, user, "MEDICINE_DEACTIVATED", "Medicine", medicine.id, previous=previous, request=request)
    db.commit()
    return {"message": "Medicine deleted successfully"}


@app.patch("/medicines/{med_id}/status")
def update_status(
    med_id: int,
    status_value: str = Query(..., alias="status"),
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("Admin", "Inventory Manager")),
):
    medicine = db.get(Medicine, med_id)
    if medicine is None:
        raise HTTPException(status_code=404, detail="Medicine not found")
    return {"message": "Status is calculated automatically", "status": serialize_medicine(db, medicine)["status"]}


@app.post("/sales", response_model=SaleOut, status_code=201)
def create_sale_compat(
    sale: SaleCreate,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("Admin", "Pharmacist")),
):
    return create_atomic_billing(
        BillingCreate(items=[{"medicine_id": sale.medicine_id, "quantity": sale.quantity, "discount": 0}], payment_method="Cash"),
        db,
        user,
        sale.price,
    )


def create_atomic_billing(
    payload: BillingCreate,
    db: Session,
    user: User,
    legacy_price: Optional[Decimal] = None,
) -> dict:
    try:
        invoice_number = f"INV-{datetime.now().strftime('%Y%m%d')}-{uuid.uuid4().hex[:8].upper()}"
        sale = Sale(
            invoice_number=invoice_number,
            customer_id=payload.customer_id,
            user_id=user.id,
            subtotal=0,
            discount=payload.discount,
            gst_amount=0,
            total_amount=0,
            payment_method=payload.payment_method,
        )
        db.add(sale)
        db.flush()

        subtotal = Decimal("0")
        gst_amount = Decimal("0")
        for requested_item in payload.items:
            medicine = db.get(Medicine, requested_item.medicine_id)
            if medicine is None or not medicine.is_active:
                raise HTTPException(status_code=404, detail=f"Medicine {requested_item.medicine_id} not found")

            remaining = requested_item.quantity
            batches = db.query(InventoryBatch).filter(
                InventoryBatch.medicine_id == medicine.id,
                InventoryBatch.quantity > 0,
                InventoryBatch.expiry_date >= date.today(),
                InventoryBatch.is_restricted.is_(False),
            ).order_by(InventoryBatch.expiry_date.asc(), InventoryBatch.id.asc()).with_for_update().all()
            available = sum(batch.quantity for batch in batches)
            if available < remaining:
                raise HTTPException(status_code=409, detail=f"Insufficient stock for {medicine.name}")

            line_quantity = requested_item.quantity
            unit_price = legacy_price / line_quantity if legacy_price is not None else medicine.mrp
            line_discount = requested_item.discount
            line_subtotal = (unit_price * line_quantity - line_discount).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            line_gst = (line_subtotal * medicine.gst_percent / Decimal("100")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            subtotal += line_subtotal
            gst_amount += line_gst

            for batch in batches:
                if remaining == 0:
                    break
                take = min(batch.quantity, remaining)
                batch.quantity -= take
                remaining -= take
                db.add(SaleItem(
                    sale_id=sale.id,
                    medicine_id=medicine.id,
                    batch_id=batch.id,
                    quantity=take,
                    unit_price=unit_price,
                    discount=line_discount if take == line_quantity else 0,
                    gst_percent=medicine.gst_percent,
                    line_total=unit_price * take,
                ))
                db.add(StockTransaction(
                    medicine_id=medicine.id,
                    batch_id=batch.id,
                    user_id=user.id,
                    transaction_type="SALE",
                    quantity=-take,
                    reference_type="sale",
                    reference_id=sale.id,
                ))

        sale.subtotal = subtotal
        sale.discount = payload.discount
        sale.gst_amount = gst_amount
        sale.total_amount = subtotal - payload.discount + gst_amount
        db.flush()
        db.commit()
        db.refresh(sale)
        return sale
    except HTTPException:
        db.rollback()
        raise
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Billing conflict; retry the transaction")


@app.post("/billing", status_code=201)
def create_billing(
    payload: BillingCreate,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("Admin", "Pharmacist")),
):
    sale = create_atomic_billing(payload, db, user)
    add_audit(db, user, "SALE_CREATED", "Sale", sale.id, new={"invoice_number": sale.invoice_number, "total": str(sale.total_amount)}, request=request)
    db.commit()
    return sale


@app.get("/sales", response_model=List[SaleOut])
def get_sales(db: Session = Depends(get_db), user: User = Depends(require_roles("Admin", "Pharmacist"))):
    sales = db.query(Sale).order_by(Sale.created_at.desc()).all()
    result = []
    for sale in sales:
        first_item = db.query(SaleItem).filter(SaleItem.sale_id == sale.id).first()
        medicine = db.get(Medicine, first_item.medicine_id) if first_item else None
        quantity = sum(item.quantity for item in db.query(SaleItem).filter(SaleItem.sale_id == sale.id).all())
        result.append({
            "id": sale.id,
            "invoice_number": sale.invoice_number,
            "quantity": quantity,
            "medicine_id": first_item.medicine_id if first_item else None,
            "medicine_name": medicine.name if medicine else None,
            "price": sale.total_amount,
            "sale_date": sale.sale_date,
            "subtotal": sale.subtotal,
            "discount": sale.discount,
            "gst_amount": sale.gst_amount,
            "total_amount": sale.total_amount,
            "payment_method": sale.payment_method,
        })
    return result


@app.post("/purchase-orders", response_model=PurchaseOrderOut, status_code=201)
def create_purchase_order(
    po: PurchaseOrderCreate,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("Admin", "Inventory Manager")),
):
    if po.supplier_id is None:
        supplier = db.query(Supplier).order_by(Supplier.id).first()
        if supplier is None:
            supplier = Supplier(name="Default Supplier", lead_time_days=7)
            db.add(supplier)
            db.flush()
        po.supplier_id = supplier.id
    if po.medicine_id is None:
        raise HTTPException(status_code=400, detail="medicine_id is required")
    medicine = db.get(Medicine, po.medicine_id)
    if medicine is None:
        raise HTTPException(status_code=404, detail="Medicine not found")

    order = PurchaseOrder(
        po_number=f"PO-{datetime.now().strftime('%Y%m%d')}-{uuid.uuid4().hex[:8].upper()}",
        supplier_id=po.supplier_id,
        status="Pending",
        created_by=user.id,
    )
    db.add(order)
    db.flush()
    item = PurchaseOrderItem(
        purchase_order_id=order.id,
        medicine_id=medicine.id,
        quantity=po.quantity,
        unit_cost=medicine.cost_price,
        batch_number=po.batch_number,
        expiry_date=po.expiry_date,
    )
    db.add(item)
    add_audit(db, user, "PURCHASE_ORDER_CREATED", "PurchaseOrder", order.id, new={"medicine_id": medicine.id, "quantity": po.quantity}, request=request)
    db.commit()
    db.refresh(order)
    return {
        "id": order.id,
        "po_number": order.po_number,
        "order_date": order.order_date,
        "status": order.status,
        "medicine_id": medicine.id,
        "medicine_name": medicine.name,
        "quantity": po.quantity,
    }


@app.get("/purchase-orders", response_model=List[PurchaseOrderOut])
def get_purchase_orders(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    result = []
    for order in db.query(PurchaseOrder).order_by(PurchaseOrder.created_at.desc()).all():
        item = db.query(PurchaseOrderItem).filter(PurchaseOrderItem.purchase_order_id == order.id).first()
        medicine = db.get(Medicine, item.medicine_id) if item else None
        result.append({
            "id": order.id,
            "po_number": order.po_number,
            "order_date": order.order_date,
            "status": "Completed" if order.status == "Received" else order.status,
            "medicine_id": item.medicine_id if item else None,
            "medicine_name": medicine.name if medicine else None,
            "quantity": item.quantity if item else 0,
        })
    return result


@app.patch("/purchase-orders/{po_id}/status")
def update_purchase_order_status(
    po_id: int,
    status_value: str = Query(..., alias="status"),
    request: Request = None,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("Admin", "Inventory Manager")),
):
    status_map = {"Pending": "Pending", "Approved": "Approved", "Received": "Received", "Completed": "Received", "Cancelled": "Cancelled", "Draft": "Draft"}
    new_status = status_map.get(status_value, status_value)
    if new_status not in {"Draft", "Pending", "Approved", "Received", "Cancelled"}:
        raise HTTPException(status_code=400, detail="Invalid purchase order status")
    order = db.get(PurchaseOrder, po_id)
    if order is None:
        raise HTTPException(status_code=404, detail="Purchase order not found")
    if new_status == "Received" and order.status != "Received":
        item = db.query(PurchaseOrderItem).filter(PurchaseOrderItem.purchase_order_id == order.id).first()
        if item is None:
            raise HTTPException(status_code=409, detail="Purchase order has no items")
        if item.expiry_date is None or item.expiry_date <= date.today():
            raise HTTPException(status_code=400, detail="A future expiry date is required")
        batch = db.query(InventoryBatch).filter(
            InventoryBatch.medicine_id == item.medicine_id,
            InventoryBatch.batch_number == (item.batch_number or "DEFAULT"),
        ).first()
        if batch:
            batch.quantity += item.quantity
            batch.supplier_id = order.supplier_id
        else:
            batch = InventoryBatch(
                medicine_id=item.medicine_id,
                supplier_id=order.supplier_id,
                batch_number=item.batch_number or "DEFAULT",
                expiry_date=item.expiry_date,
                quantity=item.quantity,
                purchase_price=item.unit_cost,
            )
            db.add(batch)
            db.flush()
        db.add(StockTransaction(
            medicine_id=item.medicine_id,
            batch_id=batch.id,
            user_id=user.id,
            transaction_type="PURCHASE_RECEIVED",
            quantity=item.quantity,
            reference_type="purchase_order",
            reference_id=order.id,
        ))
        order.received_at = datetime.utcnow()
    previous_status = order.status
    order.status = new_status
    add_audit(db, user, "PURCHASE_ORDER_STATUS_CHANGED", "PurchaseOrder", order.id, previous={"status": previous_status}, new={"status": new_status}, request=request)
    db.commit()
    return {"message": "Purchase order status updated successfully", "status": new_status}


@app.post("/refunds")
def create_refund(
    payload: RefundCreate,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("Admin", "Pharmacist")),
):
    sale = db.get(Sale, payload.sale_id)
    if sale is None:
        raise HTTPException(status_code=404, detail="Sale not found")
    refund = Refund(
        refund_number=f"REF-{datetime.now().strftime('%Y%m%d')}-{uuid.uuid4().hex[:8].upper()}",
        sale_id=sale.id,
        user_id=user.id,
        reason=payload.reason,
        amount=0,
    )
    db.add(refund)
    db.flush()
    total = Decimal("0")
    for item_payload in payload.items:
        sale_item = db.get(SaleItem, int(item_payload["sale_item_id"]))
        if sale_item is None or sale_item.sale_id != sale.id:
            raise HTTPException(status_code=400, detail="Invalid sale item")
        quantity = int(item_payload["quantity"])
        if quantity <= 0 or quantity > sale_item.quantity:
            raise HTTPException(status_code=400, detail="Refund quantity is invalid")
        restock = bool(item_payload.get("restock", False))
        amount = sale_item.unit_price * quantity
        total += amount
        db.add(RefundItem(
            refund_id=refund.id,
            sale_item_id=sale_item.id,
            quantity=quantity,
            restock=restock,
            amount=amount,
        ))
        if restock:
            batch = db.get(InventoryBatch, sale_item.batch_id)
            if batch and batch.expiry_date >= date.today() and not batch.is_restricted:
                batch.quantity += quantity
                db.add(StockTransaction(
                    medicine_id=sale_item.medicine_id,
                    batch_id=batch.id,
                    user_id=user.id,
                    transaction_type="REFUND_RESTOCK",
                    quantity=quantity,
                    reference_type="refund",
                    reference_id=refund.id,
                ))
                refund.restocked = True
    refund.amount = total
    add_audit(db, user, "REFUND_CREATED", "Refund", refund.id, new={"sale_id": sale.id, "amount": str(total)}, request=request)
    db.commit()
    return {"id": refund.id, "refund_number": refund.refund_number, "amount": total, "restocked": refund.restocked}


@app.post("/suppliers")
def create_supplier(
    payload: dict,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("Admin", "Inventory Manager")),
):
    name = str(payload.get("name", "")).strip()
    if not name:
        raise HTTPException(status_code=400, detail="Supplier name is required")
    if db.query(Supplier).filter(func.lower(Supplier.name) == name.lower()).first():
        raise HTTPException(status_code=409, detail="Supplier already exists")
    supplier = Supplier(
        name=name,
        email=payload.get("email"),
        phone=payload.get("phone"),
        address=payload.get("address"),
        lead_time_days=int(payload.get("lead_time_days", 7)),
    )
    db.add(supplier)
    db.flush()
    add_audit(db, user, "SUPPLIER_CREATED", "Supplier", supplier.id, new={"name": name}, request=request)
    db.commit()
    db.refresh(supplier)
    return supplier


@app.get("/suppliers")
def list_suppliers(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return db.query(Supplier).order_by(Supplier.name).all()


@app.get("/forecasting")
def forecasting(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    recommendations = []
    for medicine in db.query(Medicine).filter(Medicine.is_active.is_(True)).all():
        thirty_days_ago = date.today() - timedelta(days=30)
        quantity_sold = sum(
            item.quantity
            for sale in db.query(Sale).filter(Sale.sale_date >= thirty_days_ago).all()
            for item in db.query(SaleItem).filter(
                SaleItem.sale_id == sale.id,
                SaleItem.medicine_id == medicine.id,
            ).all()
        )
        average_daily = quantity_sold / 30
        available = medicine_quantity(db, medicine.id)
        supplier_lead_time = 7
        reorder_point = average_daily * supplier_lead_time
        suggested = max(0, round(reorder_point - available))
        recommendations.append({
            "medicine_id": medicine.id,
            "medicine_name": medicine.name,
            "average_daily_demand": round(average_daily, 2),
            "available_inventory": available,
            "supplier_lead_time_days": supplier_lead_time,
            "reorder_point": round(reorder_point, 2),
            "suggested_reorder_quantity": suggested,
            "warning": "Stockout risk" if available <= reorder_point else "Healthy",
        })
    return recommendations


@app.get("/audit-logs")
def audit_logs(db: Session = Depends(get_db), user: User = Depends(require_roles("Admin"))):
    return db.query(AuditLog).order_by(AuditLog.created_at.desc()).limit(500).all()


@app.get("/dashboard", response_model=DashboardResponse)
def dashboard(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    today = date.today()
    today_sales = db.query(Sale).filter(Sale.sale_date == today).all()
    sales_today = sum((sale.total_amount for sale in today_sales), Decimal("0"))
    total_items_sold = sum(
        item.quantity
        for sale in today_sales
        for item in db.query(SaleItem).filter(SaleItem.sale_id == sale.id).all()
    )
    low_stock_count = sum(
        1 for medicine in db.query(Medicine).filter(Medicine.is_active.is_(True)).all()
        if medicine_quantity(db, medicine.id) <= medicine.reorder_level
    )
    pending_orders = db.query(PurchaseOrder).filter(PurchaseOrder.status.in_(["Draft", "Pending", "Approved"])).count()
    completed_orders = db.query(PurchaseOrder).filter(PurchaseOrder.status == "Received").count()
    today_purchase_orders = db.query(PurchaseOrder).filter(
        PurchaseOrder.order_date == today,
        PurchaseOrder.status == "Received",
    ).count()

    recent_sales = []
    for sale in db.query(Sale).order_by(Sale.created_at.desc()).limit(10).all():
        first_item = db.query(SaleItem).filter(SaleItem.sale_id == sale.id).first()
        medicine = db.get(Medicine, first_item.medicine_id) if first_item else None
        quantity = sum(item.quantity for item in db.query(SaleItem).filter(SaleItem.sale_id == sale.id).all())
        recent_sales.append({
            "id": sale.id,
            "invoice_number": sale.invoice_number,
            "quantity": quantity,
            "medicine_id": first_item.medicine_id if first_item else None,
            "medicine_name": medicine.name if medicine else None,
            "price": sale.total_amount,
            "sale_date": sale.sale_date,
            "subtotal": sale.subtotal,
            "discount": sale.discount,
            "gst_amount": sale.gst_amount,
            "total_amount": sale.total_amount,
            "payment_method": sale.payment_method,
        })
    return {
        "sales_today": sales_today,
        "total_items_sold": total_items_sold,
        "low_stock_count": low_stock_count,
        "purchase_order_summary": {"pending": pending_orders, "completed": completed_orders, "total": pending_orders + completed_orders},
        "recent_sales": recent_sales,
        "purchase_today": Decimal(today_purchase_orders),
    }
