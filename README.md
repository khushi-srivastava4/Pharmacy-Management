# Pharmacy Management System

A full-stack pharmacy operations application built with React and FastAPI. It supports role-based access, batch inventory, FEFO billing, refunds, purchase receiving, demand forecasts, audit logging, PostgreSQL, Docker, and CI/CD.

## Stack

- React 19 and Axios
- FastAPI and Pydantic
- SQLAlchemy 2
- PostgreSQL 16
- Alembic
- JWT with bcrypt
- Pytest
- Docker and Docker Compose
- GitHub Actions
- Render

## Implemented Capabilities

- JWT login and Admin, Pharmacist, and Inventory Manager RBAC.
- Protected API routes and role-aware React navigation.
- Normalized medicine, batch, sale, purchase, refund, stock, supplier, user, and audit entities.
- Batch-level FEFO stock selection for billing.
- PostgreSQL `SELECT FOR UPDATE` in stock operations.
- Atomic inventory deductions and overselling prevention.
- GST, discounts, payment method, and invoice billing records.
- Full and partial refund records with optional restocking.
- Purchase orders and receipt-based batch stock updates.
- Low-stock and transparent 30-day demand forecasting.
- Supplier registration.
- Audit trails for authentication, inventory, sales, refunds, purchase orders, and role changes.
- Docker health checks and migration startup.
- Render and GitHub Actions configuration.

## Local Development

```powershell
cd E:\Pharmacy
docker compose up --build
```

Frontend: `http://localhost:3000`

API: `http://localhost:8000`

Swagger: `http://localhost:8000/docs`

PostgreSQL: `localhost:5432`

Default local database credentials are defined in `docker-compose.yml`. Replace development values before deployment.

## Backend Without Docker

Copy `.env.example` to `.env`, configure PostgreSQL, then run:

```powershell
cd backend
pip install -r requirements.txt
alembic upgrade head
uvicorn main:app --reload --host 0.0.0.0 --port 8000
```

SQLite remains available for local compatibility when `DATABASE_URL` is not set.

## Environment Variables

| Variable | Purpose |
|---|---|
| `DATABASE_URL` | SQLAlchemy PostgreSQL or SQLite URL |
| `JWT_SECRET_KEY` | Long random JWT signing secret |
| `JWT_ALGORITHM` | JWT algorithm, defaults to HS256 |
| `ACCESS_TOKEN_MINUTES` | Token lifetime |
| `CORS_ORIGINS` | Comma-separated frontend origins |
| `SEED_ADMIN_EMAIL` | Optional startup admin email |
| `SEED_ADMIN_PASSWORD` | Optional startup admin password |
| `REACT_APP_API_URL` | Frontend API URL |

Never commit real secrets. Use `.env.example` and platform secret settings.

## Database Schema

Core tables include:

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

## API Examples

```text
POST /auth/login
POST /billing
GET  /medicines
POST /medicines
GET  /dashboard
POST /purchase-orders
PATCH /purchase-orders/{id}/status
POST /refunds
GET  /forecasting
GET  /audit-logs
GET  /health
```

Swagger documentation is available at `/docs`.

## Testing

```powershell
cd backend
python -m pytest -q

cd ..\frontend\frontend
npm test -- --watchAll=false
npm run build
```

The backend suite covers authentication, RBAC, FEFO, expired/insufficient inventory behavior, and overselling under concurrent billing requests.

PostgreSQL integration tests should be supplied with `DATABASE_URL` pointing to a disposable PostgreSQL instance for deployment-grade concurrency verification.

## Deployment

The Dockerfiles, Compose file, `render.yaml`, and `.github/workflows/ci.yml` are included. Render must have PostgreSQL credentials and `JWT_SECRET_KEY` configured. The backend container runs `alembic upgrade head` before starting Uvicorn.

## Demo Credentials

No demo users are automatically created unless `SEED_ADMIN_EMAIL` and `SEED_ADMIN_PASSWORD` are set. Do not create shared production credentials; create users through the admin API.

## Live Deployment

- Frontend: https://pharmacy-management-frontend-ukjb.onrender.com
- Backend: https://pharmacy-management-1-yrxv.onrender.com

## Author

Khushi Srivastava, IIT Kharagpur

