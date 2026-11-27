"""テストの共通部品。DB は <dbname>_test（なければ作る）をマイグレーションで作り、各テストはロールバックする。"""

import os
import secrets
from collections.abc import Generator
from datetime import date, datetime, timedelta
from urllib.parse import urlsplit, urlunsplit

os.environ.setdefault("SECRET_KEY", secrets.token_urlsafe(48))
os.environ["MAIL_BACKEND"] = "console"
os.environ["TSUZURI_FAKE_AI"] = "0"
os.environ["ANTHROPIC_API_KEY"] = ""
os.environ["STATIC_DIR"] = ""

import pytest  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402
from sqlalchemy.orm import Session, sessionmaker  # noqa: E402

from alembic import command  # noqa: E402
from app.core import rate_limit  # noqa: E402
from app.core.config import get_settings  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.core.timezone import JST, jst_today  # noqa: E402
from app.db import session as db_session  # noqa: E402
from app.db.session import get_db  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Customer, CustomerTicket, Store, TicketPlan, TicketStatus, User  # noqa: E402
from app.services import mail  # noqa: E402

PASSWORD = "CorrectHorse12!"
OPEN_ALL_WEEK = {d: {"open": "09:00", "close": "21:00"} for d in ("mon", "tue", "wed", "thu", "fri", "sat", "sun")}


def _test_url(base: str) -> str:
    parts = urlsplit(base)
    name = parts.path.lstrip("/") or "tsuzuri"
    test_name = name if name.endswith("_test") else f"{name}_test"
    admin = create_engine(urlunsplit(parts._replace(path="/postgres")), isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        if conn.execute(text("SELECT 1 FROM pg_database WHERE datname = :n"), {"n": test_name}).first() is None:
            conn.execute(text(f'CREATE DATABASE "{test_name}"'))
    admin.dispose()
    return urlunsplit(parts._replace(path=f"/{test_name}"))


TEST_URL = _test_url(get_settings().database_url)
engine = create_engine(TEST_URL, connect_args=db_session.CONNECT_ARGS)


@pytest.fixture(scope="session", autouse=True)
def _schema() -> Generator[None]:
    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public"))
    config = Config(os.path.join(os.path.dirname(__file__), "..", "alembic.ini"))
    config.set_main_option("script_location", os.path.join(os.path.dirname(__file__), "..", "alembic"))
    original = get_settings().database_url
    get_settings().database_url = TEST_URL
    try:
        command.upgrade(config, "head")
    finally:
        get_settings().database_url = original
    # アプリの他の箇所（SessionLocal を直接使うもの）もテスト DB を向くようにする
    db_session.engine = engine
    db_session.SessionLocal.configure(bind=engine)
    yield


@pytest.fixture(autouse=True)
def _reset_limits(monkeypatch: pytest.MonkeyPatch) -> None:
    rate_limit.clear_all()
    monkeypatch.setattr(mail, "send_email", lambda *args, **kwargs: None)


@pytest.fixture
def db() -> Generator[Session]:
    connection = engine.connect()
    transaction = connection.begin()
    session = sessionmaker(bind=connection, join_transaction_mode="create_savepoint", expire_on_commit=False)()
    app.dependency_overrides[get_db] = lambda: session
    try:
        yield session
    finally:
        app.dependency_overrides.pop(get_db, None)
        session.close()
        transaction.rollback()
        connection.close()


class Client(TestClient):
    """CSRF Cookie を自動でヘッダーにも付ける（ブラウザの画面と同じ動き）。"""

    def request(self, method, url, *args, **kwargs):  # type: ignore[override]
        token = self.cookies.get("tsuzuri_csrf")
        if token and method.upper() not in {"GET", "HEAD", "OPTIONS"}:
            headers = dict(kwargs.pop("headers", None) or {})
            headers.setdefault("X-CSRF-Token", token)
            kwargs["headers"] = headers
        return super().request(method, url, *args, **kwargs)


@pytest.fixture
def client(db: Session) -> Client:
    return Client(app)


class Factory:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.n = 0

    def _seq(self) -> int:
        self.n += 1
        return self.n

    def store(self, **kw) -> Store:
        store = Store(
            name=kw.pop("name", f"店舗{self._seq()}"),
            business_hours=kw.pop("business_hours", OPEN_ALL_WEEK),
            web_booking_enabled=kw.pop("web_booking_enabled", True),
            phone="03-0000-0000",
            **kw,
        )
        self.db.add(store)
        self.db.flush()
        return store

    def user(self, store: Store | None = None, *, role: str = "staff", **kw) -> User:
        n = self._seq()
        user = User(
            email=kw.pop("email", f"user{n}@example.com"),
            name=kw.pop("name", f"スタッフ{n}"),
            role=role,
            store_id=None if role == "admin" else store.id,
            password_hash=hash_password(PASSWORD),
            must_change_password=kw.pop("must_change_password", False),
            weekly_shift=kw.pop("weekly_shift", None if role == "admin" else OPEN_ALL_WEEK),
            web_bookable=kw.pop("web_bookable", True),
            **kw,
        )
        self.db.add(user)
        self.db.flush()
        return user

    def customer(self, store: Store, **kw) -> Customer:
        n = self._seq()
        customer = Customer(store_id=store.id, name=kw.pop("name", f"顧客{n}"), **kw)
        self.db.add(customer)
        self.db.flush()
        return customer

    def plan(self, store: Store, **kw) -> TicketPlan:
        plan = TicketPlan(
            store_id=store.id,
            name=kw.pop("name", f"プラン{self._seq()}"),
            total_count=kw.pop("total_count", 10),
            price=kw.pop("price", 50000),
            duration_minutes=kw.pop("duration_minutes", 60),
            valid_days=kw.pop("valid_days", 90),
            web_bookable=kw.pop("web_bookable", True),
            **kw,
        )
        self.db.add(plan)
        self.db.flush()
        return plan

    def ticket(self, customer: Customer, plan: TicketPlan, **kw) -> CustomerTicket:
        ticket = CustomerTicket(
            customer_id=customer.id,
            ticket_plan_id=plan.id,
            total_count=kw.pop("total_count", plan.total_count),
            remaining_count=kw.pop("remaining_count", plan.total_count),
            price_paid=kw.pop("price_paid", plan.price),
            expires_at=kw.pop("expires_at", jst_today() + timedelta(days=plan.valid_days or 90)),
            status=kw.pop("status", TicketStatus.active),
            **kw,
        )
        self.db.add(ticket)
        self.db.flush()
        return ticket


@pytest.fixture
def make(db: Session) -> Factory:
    return Factory(db)


@pytest.fixture
def shop(make: Factory) -> dict:
    """よく使う組み合わせ: 店舗・管理者・スタッフ 2 人・顧客・10 回券。"""
    store = make.store(name="渋谷店")
    admin = make.user(role="admin", email="admin@example.com", name="管理者")
    staff = make.user(store, email="staff@example.com", name="佐藤")
    staff2 = make.user(store, email="staff2@example.com", name="鈴木")
    customer = make.customer(store, name="山田 花子", email="hanako@example.com", phone="090-1111-2222")
    plan = make.plan(store, name="10回券", total_count=10, price=50000)
    ticket = make.ticket(customer, plan)
    return {
        "store": store,
        "admin": admin,
        "staff": staff,
        "staff2": staff2,
        "customer": customer,
        "plan": plan,
        "ticket": ticket,
    }


def login(client: Client, email: str, password: str = PASSWORD):
    client.get("/api/auth/csrf")
    return client.post("/api/auth/login", json={"email": email, "password": password})


def day_at(day: date, hhmm: str) -> datetime:
    h, m = (int(x) for x in hhmm.split(":"))
    return datetime(day.year, day.month, day.day, h, m, tzinfo=JST)


def tomorrow() -> date:
    return jst_today() + timedelta(days=1)
