# Pharmacy Management System - Complete Implementation Guide

## 1. Project Overview

This project is a full-stack pharmacy operations application built with React and FastAPI. It supports role-based access, batch inventory, FEFO billing, refunds, purchase receiving, supplier management, demand forecasting, audit logging, PostgreSQL, Docker, CI/CD, and Render deployment.

## 2. Technology Stack

### Frontend

- React 19
- Axios
- React Scripts
- Nginx for production hosting

### Backend

- Python FastAPI
- Pydantic
- SQLAlchemy
- Alembic
- bcrypt
- JWT using python-jose
- Pytest
- Uvicorn

### Infrastructure

- PostgreSQL 16
- Docker
- Docker Compose
- GitHub Actions
- Render

## 3. Repository Structure

```text
Pharmacy/
├── backend/
│   ├── alembic/
│   │   ├── versions/
│   │   └── env.py
│   ├── tests/
│   │   └── test_core.py
│   ├── alembic.ini
│   ├── database.py
│   ├── Dockerfile
│   ├── main.py
│   ├── models.py
│   ├── pytest.ini
│   ├── requirements.txt
│   └── schemas.py
├── frontend/frontend/
│   ├── src/
│   ├── Dockerfile
│   ├── nginx.conf
│   └── package.json
├── .github/workflows/ci.yml
├── .env.example
├── docker-compose.yml
├── render.yaml
├── README.md
└── IMPLEMENTATION_GUIDE.md
```

## 4. Backend Architecture

The backend is organized around application, database, model, schema, and service-like API responsibilities.

### `database.py`

Configures SQLAlchemy and the database session.

- Reads `DATABASE_URL`.
- Converts legacy `postgres://` URLs to `postgresql://`.
- Enables SQLite compatibility for local development.
- Enables pool pre-ping behavior.
- Provides `SessionLocal`.
- Provides the shared declarative `Base`.

PostgreSQL format:

```text
postgresql+psycopg://username:password@host:5432/database
```

### `models.py`

Defines the SQLAlchemy entities:

- `User`
- `MedicineCategory`
- `Supplier`
- `Medicine`
- `InventoryBatch`
- `Customer`
- `Sale`
- `SaleItem`
- `PurchaseOrder`
- `PurchaseOrderItem`
- `StockTransaction`
- `Refund`
- `RefundItem`
- `AuditLog`

The models include primary keys, foreign keys, indexes, unique constraints, check constraints, relationships, and cascading delete rules where appropriate.

### `schemas.py`

Defines Pydantic input and output models for authentication, users, medicines, sales, billing, purchase orders, refunds, and dashboard responses.

Validation includes:

- Valid email addresses.
- Minimum password length.
- Positive quantities.
- Non-negative money values.
- Required billing items.
- Valid role values.

### `main.py`

Contains FastAPI application setup and all current API endpoints.

It implements:

- JWT authentication.
- Role-based authorization.
- Medicine and batch inventory management.
- Atomic FEFO billing.
- Purchase orders and receiving.
- Refund processing.
- Supplier registration.
- Demand forecasting.
- Dashboard summaries.
- Audit logging.
- Database health checks.
- Optional startup administrator seeding.

## 5. Authentication

### Supported Roles

- `Admin`
- `Pharmacist`
- `Inventory Manager`

### Password Handling

Passwords are hashed with bcrypt and are never stored as plain text.

```python
bcrypt.hashpw(password.encode(), bcrypt.gensalt())
bcrypt.checkpw(password.encode(), password_hash.encode())
```

### Login Flow

1. The client submits an email and password to `/auth/login`.
2. The backend validates the user and password.
3. The backend creates a signed JWT.
4. The frontend stores the token and role.
5. Axios sends the token as a bearer token.
6. Protected routes validate the token and user role.
7. Login success or failure is written to the audit log.

### JWT Configuration

Environment variables:

- `JWT_SECRET_KEY`
- `JWT_ALGORITHM`
- `ACCESS_TOKEN_MINUTES`

JWT payload fields include:

- User ID.
- Email.
- Role.
- Expiration.

## 6. Role-Based Authorization

| Operation | Admin | Pharmacist | Inventory Manager |
|---|---|---|---|
| Dashboard | Yes | Yes | Yes |
| View medicines | Yes | Yes | Yes |
| Create/update medicines | Yes | No | Yes |
| Billing | Yes | Yes | No |
| Refunds | Yes | Yes | No |
| Purchase orders | Yes | No | Yes |
| Receive stock | Yes | No | Yes |
| Supplier management | Yes | No | Yes |
| User management | Yes | No | No |
| Role changes | Yes | No | No |
| Audit logs | Yes | No | No |

## 7. Database Schema

### Core Tables

- `users`
- `medicine_categories`
- `suppliers`
- `medicines`
- `inventory_batches`
- `customers`
- `sales`
- `sale_items`
- `purchase_orders`
- `purchase_order_items`
- `stock_transactions`
- `refunds`
- `refund_items`
- `audit_logs`

### Medicine Data

Each medicine contains:

- Name.
- Generic name.
- Strength.
- Dosage form.
- Barcode.
- Optional category.
- MRP.
- Cost price.
- GST percentage.
- Reorder level.
- Active status.

### Inventory Batch Data

Each batch contains:

- Medicine reference.
- Optional supplier reference.
- Batch number.
- Manufacturing date.
- Expiry date.
- Quantity.
- Purchase price.
- Restricted status.

The database enforces:

- Non-negative medicine prices.
- Non-negative batch quantities.
- Unique medicine names and variants.
- Unique medicine batch numbers.
- Unique batch-independent supplier names.

## 8. Medicine Status Calculation

Medicine status is calculated instead of manually overridden:

- `Expired`: earliest available batch is expired.
- `Out of Stock`: quantity is zero.
- `Low Stock`: quantity is at or below the reorder level.
- `Active`: quantity is available and not expired.

Medicine deletion deactivates the medicine so historical sales and purchase records remain intact.

## 9. FEFO Billing

Billing uses `POST /billing`.

When billing is performed:

1. The medicine is validated.
2. Expired batches are excluded.
3. Restricted batches are excluded.
4. Batches are locked for update.
5. Batches are ordered by expiry date, then ID.
6. Stock is deducted from the earliest batch.
7. Sale records and sale items are created.
8. Stock transactions are recorded.
9. GST and invoice totals are calculated.
10. The entire operation commits atomically.

Example:

- Batch A expires in 10 days with 3 units.
- Batch B expires in 100 days with 3 units.
- A sale of 5 units consumes 3 from Batch A and 2 from Batch B.

## 10. Overselling Prevention

The billing transaction uses:

- SQLAlchemy database transactions.
- PostgreSQL `SELECT FOR UPDATE`.
- Batch stock availability checks.
- Database quantity constraints.
- Transaction rollback on failure.

Concurrent billing behavior:

- One successful transaction may commit.
- Later transactions see the reduced quantity.
- Insufficient stock requests return HTTP `409 Conflict`.
- No negative stock or partial sale is committed.

## 11. Billing Calculations

```text
line subtotal = (unit price × quantity) - item discount
line GST = line subtotal × GST percentage / 100
invoice subtotal = sum of line subtotals
invoice GST = sum of line GST
invoice total = subtotal - invoice discount + GST
```

Decimal values are used for monetary calculations.

Billing supports:

- Multiple medicines.
- Per-item quantity.
- Per-item discount.
- Invoice discount.
- Customer reference.
- Multiple payment methods.
- Unique invoice numbers.

## 12. Sales API

```text
POST /sales
POST /billing
GET  /sales
```

`POST /sales` remains as a backward-compatible single-item endpoint.

`POST /billing` is the preferred atomic billing endpoint.

Sales contain:

- Invoice number.
- Customer reference.
- Acting user.
- Subtotal.
- Discount.
- GST amount.
- Total amount.
- Payment method.
- Sale date.
- Sale items.

## 13. Stock Transactions

Every stock movement is stored in `StockTransaction`.

Supported transaction types:

- `SALE`
- `PURCHASE_RECEIVED`
- `REFUND_RESTOCK`

Transaction fields include:

- Medicine.
- Batch.
- Acting user.
- Quantity change.
- Transaction type.
- Reference type.
- Reference ID.
- Notes.
- Timestamp.

## 14. Refunds

Refund endpoint:

```text
POST /refunds
```

Refund input contains:

- Original sale ID.
- Refund reason.
- Sale item IDs.
- Quantities.
- Restock decisions.

Validation prevents:

- Unknown sales.
- Sale items from different sales.
- Negative or zero quantities.
- Refund quantities exceeding sold quantities.

Restocking occurs only when:

- Restock is explicitly requested.
- The batch has not expired.
- The batch is not restricted.

Refund records include:

- Refund number.
- Original sale.
- Acting user.
- Reason.
- Amount.
- Restocked state.
- Timestamp.

## 15. Suppliers

Endpoints:

```text
POST /suppliers
GET  /suppliers
```

Supplier fields include:

- Name.
- Email.
- Phone.
- Address.
- Lead-time days.
- Active state.

Supplier names must be unique.

## 16. Purchase Orders

Endpoints:

```text
POST   /purchase-orders
GET    /purchase-orders
PATCH  /purchase-orders/{po_id}/status
```

Supported statuses:

- `Draft`
- `Pending`
- `Approved`
- `Received`
- `Cancelled`

The legacy `Completed` status is mapped to `Received`.

Each purchase order contains:

- PO number.
- Supplier.
- Creator.
- Status.
- Order date.
- Received timestamp.
- Purchase items.

Each purchase item contains:

- Medicine.
- Quantity.
- Unit cost.
- Batch number.
- Manufacturing date.
- Expiry date.

### Receiving Stock

When receiving an order:

1. A future expiry date is required.
2. The medicine and batch are validated.
3. Existing matching batch quantity is increased, or a new batch is created.
4. Supplier information is assigned.
5. A purchase receipt stock transaction is recorded.
6. The received timestamp is set.
7. The status change is audited.
8. The transaction commits atomically.

## 17. Demand Forecasting

Endpoint:

```text
GET /forecasting
```

Forecast calculation:

```text
average daily demand = 30-day quantity sold / 30
reorder point = average daily demand × supplier lead time
suggested reorder quantity = max(0, reorder point - available inventory)
```

The response includes:

- Medicine ID.
- Medicine name.
- Average daily demand.
- Available inventory.
- Supplier lead time.
- Reorder point.
- Suggested reorder quantity.
- Stockout warning.

This is a transparent statistical forecast with no unnecessary ML dependency.

## 18. Dashboard

Endpoint:

```text
GET /dashboard
```

The dashboard returns:

- Today's sales.
- Items sold today.
- Low-stock count.
- Purchase activity.
- Pending purchase orders.
- Received purchase orders.
- Total purchase orders.
- Recent sales.

## 19. Audit Logging

Endpoint:

```text
GET /audit-logs
```

Access is restricted to Admin users.

Audit fields include:

- Acting user.
- Action.
- Entity type.
- Entity ID.
- Previous values.
- New values.
- HTTP method.
- Request path.
- Client IP address.
- Timestamp.

Logged operations include:

- Login success and failure.
- User registration.
- Role changes.
- Medicine creation and updates.
- Medicine deactivation.
- Inventory additions.
- Sales.
- Refunds.
- Purchase-order creation.
- Purchase-order status changes.
- Supplier creation.

Audit records are not editable or deletable through normal APIs.

## 20. Frontend Architecture

### Main Application

`src/App.js` provides:

- Login screen.
- JWT state.
- Logout.
- Role-aware navigation.
- Dashboard tab.
- Inventory tab.

### Axios Client

`src/api.js`:

- Reads `REACT_APP_API_URL`.
- Defaults to `http://127.0.0.1:8000`.
- Reads the JWT from local storage.
- Adds `Authorization: Bearer` headers.
- Clears stored credentials on HTTP `401`.

### Local Storage Keys

```text
pharmacy_access_token
pharmacy_user
```

### Dashboard

`src/pages/Dashboard.js` provides:

- Sales summary cards.
- Low-stock count.
- Purchase totals.
- Recent sales table.
- Purchase-order creation form.
- Role-aware sales interface.

### Sales

`src/pages/Sales.js` provides:

- Medicine selection.
- Quantity entry.
- Shopping-cart state.
- Atomic `/billing` submission.
- Success and error handling.
- Dashboard refresh.

The previous implementation submitted individual `/sales` requests for every cart item. It now submits one billing transaction.

### Inventory

`src/pages/Inventory.js` provides:

- Inventory overview.
- Medicine form.
- Medicine list.
- Inventory refresh.
- Total and status summaries.

### Medicine Form

`src/components/MedicineForm.js` provides:

- Medicine creation.
- Medicine editing.
- Quantity and expiry entry.
- MRP and cost-price entry.
- Loading state.
- Validation.
- API error handling.

### Medicine List

`src/components/MedicineList.js` provides:

- Medicine table.
- Name search.
- Status filtering.
- Editing.
- Deactivation.
- Status display.

## 21. API Endpoints

```text
GET  /health
POST /auth/register
POST /auth/login
GET  /auth/me
GET  /users
PATCH /users/{user_id}/role
POST /medicines
GET  /medicines
PUT  /medicines/{med_id}
DELETE /medicines/{med_id}
PATCH /medicines/{med_id}/status
POST /sales
POST /billing
GET  /sales
POST /purchase-orders
GET  /purchase-orders
PATCH /purchase-orders/{po_id}/status
POST /refunds
POST /suppliers
GET  /suppliers
GET  /forecasting
GET  /dashboard
GET  /audit-logs
```

Swagger documentation is available at:

```text
/docs
```

ReDoc is available at:

```text
/redoc
```

## 22. Alembic Migrations

Migration files are under `backend/alembic`.

Create a migration:

```powershell
cd backend
alembic revision --autogenerate -m "describe change"
```

Apply migrations:

```powershell
alembic upgrade head
```

Rollback one migration:

```powershell
alembic downgrade -1
```

The Docker backend automatically runs `alembic upgrade head` before starting Uvicorn.

## 23. Docker Backend

`backend/Dockerfile` provides:

- Python 3.12 slim image.
- Dependency installation.
- Port `8000`.
- `/health` health check.
- Alembic migration startup.
- Uvicorn startup.

Startup command:

```text
alembic upgrade head &&
uvicorn main:app --host 0.0.0.0 --port ${PORT:-8000}
```

## 24. Docker Frontend

`frontend/frontend/Dockerfile` uses:

- Node 20 for building.
- Nginx for production hosting.
- A React build argument for `REACT_APP_API_URL`.
- Port `80`.

Nginx supports client-side routing with:

```nginx
try_files $uri $uri/ /index.html;
```

## 25. Docker Compose

`docker-compose.yml` defines:

### PostgreSQL

- PostgreSQL 16 Alpine.
- Persistent volume.
- Database health check.

### Backend

- Builds the backend Dockerfile.
- Uses PostgreSQL.
- Defines JWT and CORS variables.
- Exposes port `8000`.

### Frontend

- Builds the frontend Dockerfile.
- Uses the backend URL.
- Exposes port `3000`.

Start:

```powershell
docker compose up --build
```

Stop:

```powershell
docker compose down
```

Delete database data:

```powershell
docker compose down -v
```

## 26. Render Deployment

`render.yaml` defines:

- Managed PostgreSQL database.
- Docker backend service.
- Docker frontend service.
- `/health` backend health check.
- Database URL environment variable.
- Generated JWT secret.
- CORS configuration.

Deployment configuration does not contain real credentials.

## 27. GitHub Actions

`.github/workflows/ci.yml` runs:

### Backend Job

- Python 3.12 setup.
- Dependency installation.
- Pytest execution.

### Frontend Job

- Node 20 setup.
- `npm ci`.
- Jest execution.
- Production build.

Deployment should remain blocked until critical checks pass.

## 28. Environment Variables

Template:

`.env.example`

### Backend

```text
DATABASE_URL
JWT_SECRET_KEY
JWT_ALGORITHM
ACCESS_TOKEN_MINUTES
CORS_ORIGINS
SEED_ADMIN_EMAIL
SEED_ADMIN_PASSWORD
```

### Frontend

```text
REACT_APP_API_URL
```

Example:

```text
REACT_APP_API_URL=http://127.0.0.1:8000
```

Never commit real credentials or JWT secrets.

Generate a JWT secret:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

## 29. Automated Testing

Backend tests are located in:

```text
backend/tests/test_core.py
```

The suite covers:

- Authentication.
- Role authorization.
- FEFO batch selection.
- Overselling prevention.
- Atomic billing.
- 50 concurrent billing requests.

Run backend tests:

```powershell
cd backend
python -m pytest -q
```

Current local status:

```text
3 tests passed
```

Run frontend tests:

```powershell
cd frontend/frontend
npm test -- --watchAll=false
npm run build
```

Current frontend status:

- Jest passed.
- Production build passed.

PostgreSQL integration tests should use a disposable PostgreSQL database to verify real `SELECT FOR UPDATE` behavior.

## 30. Health Check

Endpoint:

```text
GET /health
```

Response:

```json
{
  "status": "ok",
  "database": "connected"
}
```

Docker and Render use this endpoint to verify application readiness.

## 31. Local Setup

### Docker Setup

```powershell
docker compose up --build
```

URLs:

- Frontend: `http://localhost:3000`
- Backend: `http://localhost:8000`
- Swagger: `http://localhost:8000/docs`
- PostgreSQL: `localhost:5432`

### Backend Setup Without Docker

```powershell
cd backend
pip install -r requirements.txt
alembic upgrade head
uvicorn main:app --reload --host 0.0.0.0 --port 8000
```

### Frontend Setup

```powershell
cd frontend/frontend
npm install
npm start
```

## 32. Production Checklist

Before production deployment:

1. Set `DATABASE_URL` to managed PostgreSQL.
2. Set a strong unique `JWT_SECRET_KEY`.
3. Set explicit frontend CORS origins.
4. Configure optional seed administrator credentials.
5. Apply Alembic migrations.
6. Verify `/health`.
7. Build the frontend with the public backend URL.
8. Verify each role.
9. Test FEFO stock deductions.
10. Run PostgreSQL concurrency tests.
11. Test refund and purchase workflows.
12. Configure HTTPS.
13. Configure database backups.
14. Configure log collection.
15. Configure secret rotation and monitoring.

## 33. Known Implementation Scope

Implemented:

- Authentication and JWT RBAC.
- PostgreSQL-ready normalized database models.
- Batch inventory.
- FEFO billing.
- Atomic overselling prevention.
- Refund records.
- Purchase receiving.
- Supplier management.
- Forecasting.
- Audit logs.
- Docker and Compose.
- Render configuration.
- GitHub Actions.
- React login and role-aware navigation.
- Backend and frontend tests.

Environment-dependent items:

- Real PostgreSQL credentials.
- Real JWT secret.
- Render account credentials.
- Live deployment.
- PostgreSQL concurrency verification.
- Full production monitoring and backup configuration.
