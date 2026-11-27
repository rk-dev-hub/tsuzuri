"""体験用のデモデータ（パーソナルジム 2 店舗）を入れる。既存のデータはすべて消える。

    python -m scripts.seed_demo           # 空の DB のときだけ入れる
    python -m scripts.seed_demo --force   # 既存データを消して入れ直す

日付は実行した日を「今日」として組み立てる。乱数は固定なので、同じ日に入れれば同じ内容になる。
"""

import argparse
import random
import sys
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.core.timezone import JST, jst_today, now_jst, weekday_key
from app.db.session import SessionLocal
from app.models import (
    BusinessSettings,
    Customer,
    CustomerNote,
    CustomerTicket,
    DailyClosing,
    Reservation,
    ReservationSource,
    ReservationStatus,
    Store,
    TicketPlan,
    TicketStatus,
    User,
)
from app.services import tickets, visits

ADMIN_PASSWORD = "ChangeMe123!"
STAFF_PASSWORD = "Password123!"

TABLES = (
    "ai_usage_logs",
    "ai_briefings",
    "follow_up_dismissals",
    "audit_logs",
    "daily_closings",
    "ticket_usages",
    "visit_items",
    "visits",
    "reservations",
    "customer_tickets",
    "ticket_plans",
    "customer_notes",
    "customers",
    "customer_login_codes",
    "customer_accounts",
    "users",
    "stores",
    "business_settings",
)

WEEK = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


def hours(open_: str, close: str, *, off: tuple[str, ...] = (), overrides: dict | None = None) -> dict:
    result = {day: (None if day in off else {"open": open_, "close": close}) for day in WEEK}
    result.update(overrides or {})
    return result


def at(day: date, hhmm: str) -> datetime:
    h, m = (int(x) for x in hhmm.split(":"))
    return datetime.combine(day, time(h, m), tzinfo=JST)


@dataclass
class Profile:
    name: str
    kana: str
    gender: str
    birth: date
    staff: str
    plan: str
    first_ago: int
    interval: int
    stop_ago: int = 0
    upcoming: int | None = None  # 何日後に次の予約があるか（0 = 今日）
    upcoming_time: str | None = None
    caution: str | None = None
    goal: str | None = None
    counseling: str | None = None
    rank: str | None = None
    referral: str | None = None
    email: str | None = None
    phone: str | None = None
    address: str | None = None
    condition: list[tuple[int, str]] = field(default_factory=list)  # (何日前, 内容)
    no_show_ago: int | None = None
    request: str | None = None


SESSION_NOTES = [
    "スクワット 40kg×10×3。しゃがみが浅くなりやすいので、ボックスを使って深さを確認した。",
    "デッドリフトを導入。ヒンジ動作がまだ硬いので、ケトルベルで股関節の使い方を練習。",
    "体重は前回比 -0.6kg。食事記録はアプリで続けられている。夜の炭水化物を少し減らす提案をした。",
    "肩甲骨まわりのストレッチを中心に。デスクワークで右肩が上がりやすい。自宅でのタオルストレッチを宿題に。",
    "ベンチプレス 30kg×8×3 を安定して挙げられた。次回は 32.5kg に挑戦。",
    "有酸素 20 分＋体幹。息が上がりやすいので心拍 140 前後を目安にした。",
    "ヒップスラスト 50kg×12×3。お尻に効いている感覚がつかめてきた様子。",
    "ラットプルダウンで背中の意識づけ。腕で引きがちなので、肘から引くイメージを伝えた。",
    "姿勢評価を実施。骨盤の前傾が強め。腹圧を入れるドローインを毎回のウォームアップに追加。",
    "ストレッチ多めのメニュー。股関節の可動域が前回より広がっている。",
    "インターバル速歩 30 分。膝の調子は良好とのこと。",
    "レッグプレス 80kg×12×3。左右差が少し気になるので、片脚ずつのメニューも取り入れる。",
]

CONDITION_NOTES = [
    "寝不足気味とのこと。強度を落としてストレッチ中心に変更した。",
    "左膝に軽い違和感。ランジは見送り、レッグプレスを軽めで対応。",
    "仕事が忙しく 2 週間ぶり。最初の 10 分は軽めに戻した。",
]

GOALS = [
    "3 ヶ月で体脂肪率を 28% から 23% に。",
    "来年 4 月のハーフマラソンを完走したい。",
    "6 月の結婚式までに背中と二の腕を引き締めたい。",
    "腰痛を気にせずゴルフを楽しめる体に。",
    "健康診断の数値（中性脂肪）を改善したい。",
    "子どもと全力で走り回れる体力をつけたい。",
]

SHIBUYA: list[Profile] = [
    Profile(
        "山田 花子",
        "ヤマダ ハナコ",
        "female",
        date(1990, 4, 12),
        "佐藤 美咲",
        "diet",
        120,
        7,
        upcoming=0,
        upcoming_time="10:00",
        rank="VIP",
        referral="Instagram",
        email="yamada@example.com",
        phone="090-1111-2222",
        caution="腰椎椎間板ヘルニアの既往あり。前屈を伴う種目と高重量のデッドリフトは避ける。",
        goal=GOALS[2],
        counseling="・目的: 結婚式に向けたボディメイク\n・運動歴: 学生時代にバレーボール\n・生活: デスクワーク中心、平日は 22 時帰宅が多い",
        condition=[(9, "生理前で体が重いとのこと。下半身は軽めにして上半身中心に。")],
        request="今日は背中を中心にお願いしたいです",
    ),
    Profile(
        "田中 美咲",
        "タナカ ミサキ",
        "female",
        date(1995, 8, 3),
        "佐藤 美咲",
        "diet_month",
        28,
        5,
        stop_ago=6,
        rank="レギュラー",
        referral="紹介",
        email="tanaka@example.com",
        phone="090-2222-3333",
        goal=GOALS[0],
        counseling="・目的: 産後の体型を戻したい\n・運動歴: ほぼなし\n・生活: 在宅勤務、子ども 2 歳",
    ),
    Profile(
        "佐々木 健太",
        "ササキ ケンタ",
        "male",
        date(1988, 1, 20),
        "鈴木 拓海",
        "personal10",
        150,
        9,
        stop_ago=44,
        referral="Google 検索",
        phone="090-3333-4444",
        goal=GOALS[1],
        counseling="・目的: マラソン完走\n・運動歴: 週末にジョギング 5km\n・生活: 営業職で外食が多い",
    ),
    Profile(
        "伊藤 由美",
        "イトウ ユミ",
        "female",
        date(1982, 11, 5),
        "高橋 優花",
        "stretch10",
        90,
        10,
        upcoming=2,
        upcoming_time="16:00",
        rank="VIP",
        referral="ホームページ",
        email="ito@example.com",
        phone="090-4444-5555",
        caution="高血圧で通院中（服薬あり）。息を止める動作は避け、血圧が高い日は強度を下げる。",
        goal=GOALS[3],
    ),
    Profile(
        "渡辺 翔太",
        "ワタナベ ショウタ",
        "male",
        date(1993, 6, 30),
        "鈴木 拓海",
        "personal10",
        80,
        6,
        upcoming=0,
        upcoming_time="13:00",
        phone="090-5555-6666",
        goal=GOALS[4],
        condition=[(13, "右肩に張り。プレス系は可動域を狭めて実施。")],
    ),
    Profile(
        "小林 麻衣",
        "コバヤシ マイ",
        "female",
        date(1998, 2, 14),
        "佐藤 美咲",
        "trial",
        12,
        999,
        referral="Instagram",
        phone="090-6666-7777",
        counseling="・目的: 姿勢改善と運動習慣づくり\n・運動歴: ヨガを少し\n・生活: 立ち仕事（アパレル）",
    ),
    Profile(
        "加藤 大輔",
        "カトウ ダイスケ",
        "male",
        date(1985, 9, 9),
        "高橋 優花",
        "diet_once",
        60,
        5,
        phone="090-7777-8888",
        goal=GOALS[0],
    ),
    Profile(
        "吉田 さくら",
        "ヨシダ サクラ",
        "female",
        date(1991, 3, 27),
        "高橋 優花",
        "personal10",
        110,
        8,
        upcoming=0,
        upcoming_time="15:00",
        referral="紹介",
        phone="080-1234-0001",
        email="yoshida@example.com",
        goal=GOALS[5],
    ),
    Profile(
        "山本 拓也",
        "ヤマモト タクヤ",
        "male",
        date(1979, 12, 2),
        "鈴木 拓海",
        "personal10",
        170,
        7,
        upcoming=1,
        upcoming_time="19:00",
        rank="VIP",
        phone="080-1234-0002",
        caution="糖尿病（2 型）の治療中。運動前に補食を確認する。",
    ),
    Profile(
        "中村 彩",
        "ナカムラ アヤ",
        "female",
        date(1996, 7, 18),
        "佐藤 美咲",
        "single",
        70,
        14,
        upcoming=3,
        upcoming_time="11:00",
        referral="Instagram",
        phone="080-1234-0003",
    ),
    Profile(
        "井上 剛",
        "イノウエ ツヨシ",
        "male",
        date(1975, 5, 5),
        "鈴木 拓海",
        "stretch10",
        130,
        12,
        stop_ago=40,
        phone="080-1234-0004",
        goal=GOALS[3],
    ),
    Profile(
        "木村 美穂",
        "キムラ ミホ",
        "female",
        date(1987, 10, 10),
        "高橋 優花",
        "diet",
        50,
        6,
        upcoming=0,
        upcoming_time="17:30",
        phone="080-1234-0005",
        goal=GOALS[0],
        no_show_ago=20,
    ),
    Profile(
        "林 直樹",
        "ハヤシ ナオキ",
        "male",
        date(1990, 8, 8),
        "佐藤 美咲",
        "single",
        18,
        999,
        referral="Google 検索",
        phone="080-1234-0006",
        counseling="・目的: 筋力アップ\n・運動歴: 学生時代にサッカー\n・生活: エンジニア、在宅勤務が多い",
    ),
    Profile(
        "清水 結衣",
        "シミズ ユイ",
        "female",
        date(2000, 1, 30),
        "佐藤 美咲",
        "personal10",
        60,
        7,
        upcoming=5,
        upcoming_time="18:00",
        phone="080-1234-0007",
    ),
    Profile(
        "森 健一",
        "モリ ケンイチ",
        "male",
        date(1968, 4, 4),
        "高橋 優花",
        "stretch10",
        160,
        14,
        upcoming=0,
        upcoming_time="11:00",
        phone="080-1234-0008",
        caution="人工股関節（右）。深くしゃがむ動作と脚を内側にひねる動作は禁止。",
    ),
    Profile(
        "池田 愛",
        "イケダ アイ",
        "female",
        date(1993, 9, 21),
        "鈴木 拓海",
        "diet_once",
        75,
        6,
        phone="080-1234-0009",
        goal=GOALS[2],
    ),
    Profile(
        "橋本 大地",
        "ハシモト ダイチ",
        "male",
        date(1997, 11, 11),
        "鈴木 拓海",
        "single",
        95,
        21,
        upcoming=6,
        upcoming_time="20:00",
        phone="080-1234-0010",
    ),
    Profile(
        "石川 葵",
        "イシカワ アオイ",
        "female",
        date(1989, 2, 2),
        "高橋 優花",
        "personal10",
        45,
        7,
        upcoming=1,
        upcoming_time="14:00",
        phone="080-1234-0011",
        goal=GOALS[5],
    ),
]

SHINJUKU: list[Profile] = [
    Profile(
        "前田 涼子",
        "マエダ リョウコ",
        "female",
        date(1986, 6, 6),
        "西田 健",
        "personal10",
        100,
        8,
        upcoming=0,
        upcoming_time="11:00",
        phone="080-2234-0001",
        goal=GOALS[0],
    ),
    Profile(
        "藤田 浩二",
        "フジタ コウジ",
        "male",
        date(1972, 3, 3),
        "森 彩",
        "stretch10",
        120,
        10,
        upcoming=1,
        upcoming_time="15:00",
        phone="080-2234-0002",
        caution="腰痛持ち。うつ伏せが長く続くと痛む。",
    ),
    Profile(
        "岡田 美紀",
        "オカダ ミキ",
        "female",
        date(1994, 12, 24),
        "西田 健",
        "single",
        40,
        14,
        stop_ago=25,
        phone="080-2234-0003",
    ),
    Profile(
        "後藤 誠",
        "ゴトウ マコト",
        "male",
        date(1981, 7, 7),
        "西田 健",
        "personal10",
        140,
        7,
        upcoming=2,
        upcoming_time="18:00",
        phone="080-2234-0004",
        goal=GOALS[4],
    ),
    Profile(
        "長谷川 楓", "ハセガワ カエデ", "female", date(1999, 5, 15), "森 彩", "trial", 9, 999, phone="080-2234-0005"
    ),
]

SHIORI_CUSTOMERS = [
    # 顧客向け予約アプリで試せるお客様（ログインは 6 桁コード。Mailpit で受け取る）
    ("customer@example.com", "ウェブ 花子", "ウェブ ハナコ", "090-0000-0000", ["diet_month", "training_stretch"]),
    ("member@example.com", "会員 四郎", "カイイン シロウ", "090-3333-0000", ["single", "single"]),
    ("nocourse@example.com", "ウェブ 太郎", "ウェブ タロウ", "090-1111-0000", []),
    ("noticket@example.com", "無券 五郎", "ムケン ゴロウ", "090-4444-0000", []),
    ("nophone@example.com", "電話なし 次郎", "デンワナシ ジロウ", None, ["single"]),
    ("multi@example.com", "マルチ 三郎", "マルチ サブロウ", "090-2222-0000", ["single"]),
]


class Seeder:
    def __init__(self, db: Session, today: date) -> None:
        self.db = db
        self.today = today
        self.rng = random.Random(20261126)
        self.busy: dict[tuple, list[tuple[datetime, datetime]]] = {}
        self.admin: User
        self.plans: dict[tuple[str, str], TicketPlan] = {}
        self.staff: dict[str, User] = {}

    # ---- マスタ ----
    def masters(self) -> tuple[Store, Store]:
        db = self.db
        db.add(BusinessSettings(id=1, business_name="Kinari Personal Gym"))
        shibuya = Store(
            name="渋谷店",
            address="東京都渋谷区神南 1-2-3 サンプルビル 4F",
            phone="03-1234-5678",
            business_hours=hours("09:00", "21:00", overrides={"sun": {"open": "10:00", "close": "18:00"}}),
            web_booking_enabled=True,
        )
        shinjuku = Store(
            name="新宿店",
            address="東京都新宿区西新宿 1-2-3 サンプルタワー 5F",
            phone="03-8765-4321",
            business_hours=hours("10:00", "20:00", off=("wed",)),
            web_booking_enabled=True,
        )
        db.add_all([shibuya, shinjuku])
        db.flush()
        self.admin = User(
            email="admin@example.com",
            name="小川 聡",
            role="admin",
            password_hash=hash_password(ADMIN_PASSWORD),
        )
        members = [
            ("sato@example.com", "佐藤 美咲", shibuya, hours("09:00", "18:00", off=("sun",)), True),
            ("suzuki@example.com", "鈴木 拓海", shibuya, hours("12:00", "21:00", off=("mon", "sun")), True),
            ("takahashi@example.com", "高橋 優花", shibuya, hours("10:00", "19:00", off=("wed",)), True),
            ("nishida@example.com", "西田 健", shinjuku, hours("10:00", "19:00", off=("wed", "sun")), True),
            ("mori@example.com", "森 彩", shinjuku, hours("11:00", "20:00", off=("wed", "thu")), True),
        ]
        db.add(self.admin)
        for email, name, store, shift, web in members:
            user = User(
                email=email,
                name=name,
                role="staff",
                store_id=store.id,
                weekly_shift=shift,
                web_bookable=web,
                password_hash=hash_password(STAFF_PASSWORD),
            )
            db.add(user)
            self.staff[name] = user
        plan_specs = {
            "single": ("パーソナルトレーニング1回", 1, 8800, 60, 60, True),
            "diet_month": ("ダイエット1ヶ月コース", 8, 64000, 60, 35, True),
            "diet": ("ダイエット2ヶ月コース", 16, 121600, 60, 70, True),
            "personal10": ("パーソナルトレーニング10回券", 10, 79200, 60, 180, True),
            "stretch_single": ("パートナーストレッチ1回", 1, 4400, 30, 60, True),
            "stretch10": ("パートナーストレッチ10回券", 10, 39600, 30, 180, True),
            "training_stretch": ("トレーニング＋ストレッチ1回", 1, 12100, 90, 60, True),
            "trial": ("体験レッスン", 1, 3300, 60, 30, False),
            "nutrition": ("食事指導カウンセリング", 1, 6600, 60, 60, False),
        }
        for store, price_rate in ((shibuya, 1.0), (shinjuku, 1.05)):
            for key, (name, count, price, minutes, days, web) in plan_specs.items():
                if store is shinjuku and key in {"diet", "nutrition"}:
                    continue
                plan = TicketPlan(
                    store_id=store.id,
                    name=name,
                    total_count=count,
                    price=int(round(price * price_rate / 10) * 10),
                    duration_minutes=minutes,
                    valid_days=days,
                    web_bookable=web,
                )
                db.add(plan)
                self.plans[(str(store.id), key)] = plan
        db.flush()
        return shibuya, shinjuku

    # ---- 共通 ----
    def plan(self, store: Store, key: str) -> TicketPlan:
        return self.plans[(str(store.id), key)]

    def buy(self, customer: Customer, plan: TicketPlan, day: date) -> CustomerTicket:
        ticket = CustomerTicket(
            customer_id=customer.id,
            ticket_plan_id=plan.id,
            purchased_at=at(day, "09:30"),
            expires_at=day + timedelta(days=plan.valid_days) if plan.valid_days else None,
            total_count=plan.total_count,
            remaining_count=plan.total_count,
            price_paid=plan.price,
            status=TicketStatus.active,
            created_by=self.admin.id,
        )
        self.db.add(ticket)
        self.db.flush()
        return ticket

    def usable_ticket(self, customer: Customer, plan: TicketPlan, day: date) -> CustomerTicket:
        reserved = dict(
            self.db.execute(
                select(Reservation.customer_ticket_id, func.count())
                .where(Reservation.customer_id == customer.id, Reservation.status == ReservationStatus.confirmed)
                .group_by(Reservation.customer_ticket_id)
            ).all()
        )
        for ticket in (
            self.db.execute(
                select(CustomerTicket)
                .where(
                    CustomerTicket.customer_id == customer.id,
                    CustomerTicket.ticket_plan_id == plan.id,
                    CustomerTicket.status == TicketStatus.active,
                )
                .order_by(CustomerTicket.expires_at)
            )
            .unique()
            .scalars()
        ):
            if (ticket.expires_at is None or ticket.expires_at >= day) and ticket.remaining_count - reserved.get(
                ticket.id, 0
            ) > 0:
                return ticket
        return self.buy(customer, plan, day)

    def slot(self, store: Store, staff: User, day: date, minutes: int, prefer: str | None = None) -> datetime | None:
        key = weekday_key(day)
        shift, store_hours = (staff.weekly_shift or {}).get(key), (store.business_hours or {}).get(key)
        if not shift or not store_hours:
            return None
        open_ = max(at(day, shift["open"]), at(day, store_hours["open"]))
        close = min(at(day, shift["close"]), at(day, store_hours["close"]))
        starts = []
        cursor = open_
        while cursor + timedelta(minutes=minutes) <= close:
            starts.append(cursor)
            cursor += timedelta(minutes=30)
        if prefer:
            wanted = at(day, prefer)
            starts.sort(key=lambda s: abs((s - wanted).total_seconds()))
        else:
            self.rng.shuffle(starts)
        booked = self.busy.setdefault((staff.id, day), [])
        for start in starts:
            end = start + timedelta(minutes=minutes)
            if all(end <= b or start >= e for b, e in booked):
                booked.append((start, end))
                return start
        return None

    def reserve(
        self,
        store: Store,
        customer: Customer,
        staff: User,
        ticket: CustomerTicket,
        start: datetime,
        status: str,
        source: str = ReservationSource.manual,
        notes: str | None = None,
    ) -> Reservation:
        reservation = Reservation(
            store_id=store.id,
            customer_id=customer.id,
            staff_id=staff.id,
            customer_ticket_id=ticket.id,
            start_at=start,
            end_at=start + timedelta(minutes=ticket.plan.duration_minutes),
            status=status,
            source=source,
            notes=notes,
            created_by=self.admin.id,
        )
        reservation.created_at = start - timedelta(days=self.rng.randint(2, 10))
        self.db.add(reservation)
        self.db.flush()
        return reservation

    def note(self, customer: Customer, author: User, kind: str, content: str, when: datetime) -> None:
        self.db.add(
            CustomerNote(customer_id=customer.id, author_id=author.id, kind=kind, content=content, created_at=when)
        )

    # ---- 顧客の通い方 ----
    def history(self, store: Store, profile: Profile, index: int) -> None:
        db, today = self.db, self.today
        staff = self.staff[profile.staff]
        customer = Customer(
            store_id=store.id,
            name=profile.name,
            name_kana=profile.kana,
            gender=profile.gender,
            birth_date=profile.birth,
            phone=profile.phone,
            email=profile.email,
            address=profile.address,
            referral_source=profile.referral,
            rank=profile.rank,
            caution=profile.caution,
        )
        customer.created_at = at(today - timedelta(days=profile.first_ago + 3), "12:00")
        db.add(customer)
        db.flush()
        main_key = {"diet_once": "diet_month"}.get(profile.plan, profile.plan)
        plan = self.plan(store, main_key)
        first_day = today - timedelta(days=profile.first_ago)
        # 初回は体験から入る人が多い
        trial = self.plan(store, "trial")
        start = None
        if profile.plan != "single":
            for _ in range(7):  # 担当の休みの日なら翌日以降にずらす
                start = self.slot(store, staff, first_day, trial.duration_minutes)
                if start:
                    break
                first_day += timedelta(days=1)
        day = first_day
        visits_done = 0
        if start:
            reservation = self.reserve(
                store,
                customer,
                staff,
                self.buy(customer, trial, first_day - timedelta(days=3)),
                start,
                ReservationStatus.confirmed,
            )
            self.complete(reservation)
            visits_done += 1
            self.note(customer, staff, "counseling", profile.counseling or self._counseling(profile), start)
            if profile.goal:
                self.note(customer, staff, "goal", profile.goal, start + timedelta(minutes=50))
            day = first_day + timedelta(days=max(profile.interval // 2, 3))
        if profile.plan == "trial":
            return self._upcoming(store, customer, staff, profile)
        first_ticket: CustomerTicket | None = None
        stop_day = today - timedelta(days=profile.stop_ago or 1)
        while day <= stop_day:
            start = self.slot(store, staff, day, plan.duration_minutes)
            if start is None:
                day += timedelta(days=1)
                continue
            if (
                profile.plan == "diet_once"
                and first_ticket is not None
                and (first_ticket.remaining_count == 0 or (first_ticket.expires_at and first_ticket.expires_at < day))
            ):
                break  # コースを 1 回だけ買って終わった人
            ticket = self.usable_ticket(customer, plan, day)
            first_ticket = first_ticket or ticket
            status = ReservationStatus.confirmed
            no_show = profile.no_show_ago is not None and abs((today - day).days - profile.no_show_ago) <= 3
            reservation = self.reserve(
                store,
                customer,
                staff,
                ticket,
                start,
                status,
                source=ReservationSource.web if self.rng.random() < 0.35 else ReservationSource.manual,
            )
            if no_show:
                reservation.status = ReservationStatus.no_show
                visits.record_no_show(db, reservation)
                profile.no_show_ago = None
            else:
                self.complete(reservation)
                visits_done += 1
                if self.rng.random() < 0.55 or visits_done <= 2:
                    self.note(
                        customer,
                        staff,
                        "session",
                        self.rng.choice(SESSION_NOTES),
                        reservation.end_at + timedelta(minutes=5),
                    )
            gap = profile.interval + self.rng.randint(-2, 2)
            day += timedelta(days=max(gap, 2))
        for days_ago, content in profile.condition:
            self.note(customer, staff, "condition", content, at(today - timedelta(days=days_ago), "18:30"))
        if index % 4 == 1:
            self.note(
                customer,
                staff,
                "condition",
                self.rng.choice(CONDITION_NOTES),
                at(today - timedelta(days=self.rng.randint(15, 40)), "19:00"),
            )
        self._upcoming(store, customer, staff, profile)

    def _counseling(self, profile: Profile) -> str:
        return (
            "・目的: "
            + (profile.goal or "体力づくり")
            + "\n・運動歴: ジム通いは初めて\n・生活: 平日は仕事帰りに通いたい"
        )

    def _upcoming(self, store: Store, customer: Customer, staff: User, profile: Profile) -> None:
        if profile.upcoming is None:
            return
        key = {"diet_once": "diet_month", "trial": "single"}.get(profile.plan, profile.plan)
        plan = self.plan(store, key)
        day = self.today + timedelta(days=profile.upcoming)
        start = self.slot(store, staff, day, plan.duration_minutes, prefer=profile.upcoming_time)
        if start is None:
            return
        ticket = self.usable_ticket(customer, plan, self.today)
        reservation = self.reserve(
            store,
            customer,
            staff,
            ticket,
            start,
            ReservationStatus.confirmed,
            source=ReservationSource.web if profile.request else ReservationSource.manual,
            notes=profile.request,
        )
        if profile.upcoming == 0 and start + timedelta(minutes=plan.duration_minutes) <= now_jst():
            self.complete(reservation)

    def complete(self, reservation: Reservation) -> None:
        visits.visit_from_reservation(self.db, reservation, self.admin)
        reservation.status = ReservationStatus.completed

    # ---- 顧客向け予約アプリのお客様 ----
    def web_customers(self, shibuya: Store, shinjuku: Store) -> None:
        for email, name, kana, phone, plan_keys in SHIORI_CUSTOMERS:
            stores = [shibuya, shinjuku] if email.startswith("multi@") else [shibuya]
            for store in stores:
                customer = Customer(
                    store_id=store.id, name=name, name_kana=kana, phone=phone, email=email, referral_source="Web サイト"
                )
                self.db.add(customer)
                self.db.flush()
                keys = plan_keys if store is shibuya else ["stretch_single"]
                for key in keys:
                    self.buy(customer, self.plan(store, key), self.today - timedelta(days=2))

    # ---- 営業終了 ----
    def closings(self, store: Store) -> None:
        # 昨日以前は締め済みにする（昨日だけ未締めにして、締め忘れのお知らせを見せる）
        first = self.today - timedelta(days=200)
        day = first
        while day < self.today - timedelta(days=1):
            if (store.business_hours or {}).get(weekday_key(day)):
                self.db.add(
                    DailyClosing(
                        store_id=store.id, business_date=day, closed_by=self.admin.id, closed_at=at(day, "21:30")
                    )
                )
            day += timedelta(days=1)

    def run(self) -> None:
        shibuya, shinjuku = self.masters()
        for index, profile in enumerate(SHIBUYA):
            self.history(shibuya, profile, index)
        for index, profile in enumerate(SHINJUKU):
            self.history(shinjuku, profile, index)
        # 昨日の予約を 1 件だけ「未完了」のまま残す（締めの画面で一括完了を試せる）
        self.leftover(shibuya)
        self.web_customers(shibuya, shinjuku)
        self.closings(shibuya)
        self.closings(shinjuku)
        self.db.flush()
        tickets.expire_overdue(self.db, today=self.today)
        self.db.commit()

    def leftover(self, store: Store) -> None:
        yesterday = self.today - timedelta(days=1)
        staff = self.staff["佐藤 美咲"]
        customer = self.db.execute(select(Customer).where(Customer.name == "中村 彩")).unique().scalars().first()
        plan = self.plan(store, "single")
        start = self.slot(store, staff, yesterday, plan.duration_minutes, prefer="17:00")
        if customer and start:
            ticket = self.usable_ticket(customer, plan, yesterday)
            self.reserve(store, customer, staff, ticket, start, ReservationStatus.confirmed)


def is_empty(db: Session) -> bool:
    return db.execute(select(func.count(User.id))).scalar_one() == 0


def main() -> None:
    parser = argparse.ArgumentParser(description="体験用のデモデータを入れる")
    parser.add_argument("--force", action="store_true", help="既存のデータを消して入れ直す")
    parser.add_argument("--if-empty", action="store_true", help="ユーザーが 1 人もいないときだけ入れる")
    args = parser.parse_args()
    db = SessionLocal()
    try:
        if not is_empty(db):
            if args.if_empty:
                print("データがあるため、デモデータは入れませんでした。")
                return
            if not args.force:
                print("データがすでにあります。消して入れ直すときは --force を付けてください。", file=sys.stderr)
                sys.exit(1)
        db.execute(text(f"TRUNCATE TABLE {', '.join(TABLES)} RESTART IDENTITY CASCADE"))
        Seeder(db, jst_today()).run()
        print("デモデータを入れました。")
        print(f"  管理者:   admin@example.com / {ADMIN_PASSWORD}")
        print(f"  スタッフ: sato@example.com など / {STAFF_PASSWORD}")
        print("  （初回ログイン時にパスワードの変更を求められます）")
    finally:
        db.close()


if __name__ == "__main__":
    main()
