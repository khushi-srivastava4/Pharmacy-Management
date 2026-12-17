from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import main
from database import Base
from models import InventoryBatch, Medicine, Sale, SaleItem, User


@pytest.fixture()
def test_db(tmp_path):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'test.db'}",
        connect_args={"check_same_thread": False},
        pool_pre_ping=True,
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    db = TestingSessionLocal()
    db.add_all([
        User(email="admin@example.com", full_name="Test Admin", password_hash=main.hash_password("password123"), role="Admin"),
        User(email="pharmacist@example.com", full_name="Test Pharmacist", password_hash=main.hash_password("password123"), role="Pharmacist"),
        User(email="inventory@example.com", full_name="Test Inventory", password_hash=main.hash_password("password123"), role="Inventory Manager"),
    ])
    db.commit()

    main.app.dependency_overrides[main.get_db] = lambda: TestingSessionLocal()
    yield TestingSessionLocal

    main.app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)


@pytest.fixture()
def client(test_db):
    with TestClient(main.app) as test_client:
        yield test_client


def login(client, email="admin@example.com"):
    response = client.post("/auth/login", json={"email": email, "password": "password123"})
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_login_and_role_authorization(client):
    headers = login(client)
    assert client.get("/auth/me", headers=headers).status_code == 200

    inventory_headers = login(client, "inventory@example.com")
    assert client.get("/users", headers=inventory_headers).status_code == 403


def test_fefo_and_no_overselling(client, test_db):
    db = test_db()
    medicine = Medicine(name="FEFO Medicine", mrp=10, cost_price=5, gst_percent=0)
    db.add(medicine)
    db.flush()
    db.add_all([
        InventoryBatch(medicine_id=medicine.id, batch_number="EARLY", expiry_date=date.today() + timedelta(days=10), quantity=3),
        InventoryBatch(medicine_id=medicine.id, batch_number="LATER", expiry_date=date.today() + timedelta(days=100), quantity=3),
    ])
    db.commit()
    medicine_id = medicine.id
    db.close()

    headers = login(client, "pharmacist@example.com")
    response = client.post(
        "/billing",
        headers=headers,
        json={"items": [{"medicine_id": medicine_id, "quantity": 5, "discount": 0}], "payment_method": "Cash"},
    )
    assert response.status_code == 201

    db = test_db()
    early = db.query(InventoryBatch).filter(InventoryBatch.batch_number == "EARLY").one()
    later = db.query(InventoryBatch).filter(InventoryBatch.batch_number == "LATER").one()
    assert early.quantity == 0
    assert later.quantity == 1

    oversell = client.post(
        "/billing",
        headers=headers,
        json={"items": [{"medicine_id": medicine_id, "quantity": 2, "discount": 0}], "payment_method": "Cash"},
    )
    assert oversell.status_code == 409
    db.close()


def test_billing_is_atomic(client, test_db):
    db = test_db()
    medicine = Medicine(name="Limited Medicine", mrp=20, cost_price=10)
    db.add(medicine)
    db.flush()
    db.add(InventoryBatch(
        medicine_id=medicine.id,
        batch_number="LIMITED",
        expiry_date=date.today() + timedelta(days=30),
        quantity=10,
    ))
    db.commit()
    medicine_id = medicine.id
    db.close()

    headers = login(client, "pharmacist@example.com")

    def bill(_):
        with TestClient(main.app) as threaded_client:
            return threaded_client.post(
                "/billing",
                headers=headers,
                json={"items": [{"medicine_id": medicine_id, "quantity": 1, "discount": 0}], "payment_method": "Cash"},
            ).status_code

    with ThreadPoolExecutor(max_workers=20) as executor:
        statuses = list(executor.map(bill, range(50)))

    assert statuses.count(201) == 10
    assert statuses.count(409) == 40

    db = test_db()
    batch = db.query(InventoryBatch).filter(InventoryBatch.medicine_id == medicine_id).one()
    sales_count = db.query(Sale).count()
    sale_items_count = db.query(SaleItem).count()
    assert batch.quantity == 0
    assert sales_count == 10
    assert sale_items_count == 10
    db.close()
