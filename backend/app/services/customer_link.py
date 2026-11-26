"""顧客向け予約アプリのアカウントと、店舗ごとの顧客レコードの紐付け。

顧客向け予約アプリは、**店舗が顧客として登録済みの人だけ**が使える。登録済みかどうかは、
店舗の顧客レコード（Customer）に同じメールアドレスがあるかで判断する。

- 電話番号・氏名だけが一致するレコードには紐付けない（他人の来店履歴・コースが見えるのを防ぐため）
- 使えるのは、有効な顧客レコードで、店舗が有効かつWeb予約の受付をONにしているもの
- 1つのアカウントは1店舗につき1つの顧客レコードにだけ紐付く（同じ店舗に同じメールアドレスの顧客が複数いれば、古い方）
- 紐付けはログインのたびに行う（ログイン後に別の店舗へ顧客登録された場合も、次のログインから使えるようになる）
"""

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Customer, CustomerAccount, Store


def _eligible_customers_stmt(email: str):
    """このメールアドレスで、顧客向け予約アプリを使える顧客レコード。"""
    return (
        select(Customer)
        .join(Store, Store.id == Customer.store_id)
        .where(
            func.lower(Customer.email) == email.lower(),
            Customer.is_active.is_(True),
            Store.is_active.is_(True),
            Store.web_booking_enabled.is_(True),
        )
        .order_by(Customer.created_at, Customer.id)
    )


def is_registered_customer_email(db: Session, email: str) -> bool:
    """店舗に顧客として登録されているメールアドレスか（ログインコードを送ってよいか）。"""
    return db.execute(_eligible_customers_stmt(email).limit(1)).first() is not None


def link_customer_records(db: Session, account: CustomerAccount) -> list[Customer]:
    """アカウントのメールアドレスと一致する顧客レコードを、まだ紐付いていない店舗の分だけ紐付ける。
    紐付いている（使える）顧客レコードをすべて返す。"""
    customers = list(db.execute(_eligible_customers_stmt(account.email)).unique().scalars().all())
    linked_store_ids = {customer.store_id for customer in customers if customer.customer_account_id == account.id}

    linked: list[Customer] = []
    for customer in customers:
        if customer.customer_account_id == account.id:
            linked.append(customer)
        elif customer.customer_account_id is None and customer.store_id not in linked_store_ids:
            customer.customer_account_id = account.id
            linked_store_ids.add(customer.store_id)
            linked.append(customer)
    db.flush()
    return linked


def my_customers(db: Session, account: CustomerAccount) -> list[Customer]:
    """アカウントが今使える顧客レコード（店舗名順）。"""
    stmt = (
        select(Customer)
        .join(Store, Store.id == Customer.store_id)
        .where(
            Customer.customer_account_id == account.id,
            Customer.is_active.is_(True),
            Store.is_active.is_(True),
            Store.web_booking_enabled.is_(True),
        )
        .order_by(Store.name, Store.id)
    )
    return list(db.execute(stmt).unique().scalars().all())


def my_customer_for_store(db: Session, account: CustomerAccount, store_id: uuid.UUID) -> Customer | None:
    """その店舗で、アカウントが使える顧客レコード。使えない店舗（未登録・停止・受付OFF）は None。"""
    for customer in my_customers(db, account):
        if customer.store_id == store_id:
            return customer
    return None
