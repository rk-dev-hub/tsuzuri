from datetime import timedelta

import pytest

from app.ai import tasks
from app.ai.privacy import mask
from app.core.config import get_settings
from app.core.timezone import jst_today
from app.models import AiUsageLog, CustomerNote, Reservation
from app.services import reports
from tests.conftest import day_at, login


@pytest.fixture
def reservation(db, shop):
    shop["customer"].caution = "腰痛あり。前屈は避ける。連絡先 090-1234-5678"
    shop["customer"].birth_date = jst_today().replace(year=jst_today().year - 34)
    db.add(
        CustomerNote(
            customer_id=shop["customer"].id,
            author_id=shop["staff"].id,
            kind="goal",
            content="山田 花子さんは 3 ヶ月で 5kg 減らしたい。mail: hanako@example.com",
        )
    )
    r = Reservation(
        store_id=shop["store"].id,
        customer_id=shop["customer"].id,
        staff_id=shop["staff"].id,
        customer_ticket_id=shop["ticket"].id,
        start_at=day_at(jst_today() + timedelta(days=1), "10:00"),
        end_at=day_at(jst_today() + timedelta(days=1), "11:00"),
    )
    db.add(r)
    db.flush()
    return r


def test_facts_exclude_personal_data(db, shop, reservation):
    facts = tasks.briefing_facts(db, reservation)
    text = str(facts)
    for secret in ("山田", "花子", "090-1234-5678", "hanako@example.com", "佐藤"):
        assert secret not in text
    assert facts["お客様"]["年代"] == "30代"


def test_mask_helper():
    masked = mask("佐藤さんに 03-1234-5678 か a@b.jp へ", ["佐藤"])
    assert "03-1234-5678" not in masked and "a@b.jp" not in masked and "佐藤" not in masked


def test_briefing_without_key_uses_template_and_caches(client, db, shop, reservation):
    login(client, "staff@example.com")
    first = client.get(f"/api/ai/briefings/{reservation.id}").json()
    assert first["source"] == "template" and first["cached"] is False
    assert "腰痛" in first["cautions"]
    second = client.get(f"/api/ai/briefings/{reservation.id}").json()
    assert second["cached"] is True
    assert client.get("/api/ai/status").json() == {"enabled": False, "model": None}


def test_fake_ai_marks_source_and_logs_usage(client, db, shop, reservation, monkeypatch):
    monkeypatch.setattr(get_settings(), "tsuzuri_fake_ai", True)
    login(client, "staff@example.com")
    res = client.get(f"/api/ai/briefings/{reservation.id}").json()
    assert res["source"] == "ai" and res["recap"].startswith("［Tsuzuri］")
    assert db.query(AiUsageLog).count() == 1
    # 入力が変わればキャッシュを使わず作り直す
    db.add(
        CustomerNote(customer_id=shop["customer"].id, author_id=shop["staff"].id, kind="condition", content="膝が痛い")
    )
    db.flush()
    assert client.get(f"/api/ai/briefings/{reservation.id}").json()["cached"] is False


def test_hourly_limit_falls_back(client, db, shop, reservation, monkeypatch):
    monkeypatch.setattr(get_settings(), "tsuzuri_fake_ai", True)
    monkeypatch.setattr(get_settings(), "tsuzuri_ai_hourly_limit", 0)
    login(client, "staff@example.com")
    res = client.post("/api/ai/note-draft", json={"customer_id": str(shop["customer"].id), "text": "スクワット30kg"})
    assert res.json()["source"] == "template" and res.json()["rate_limited"] is True


def test_note_draft_does_not_write(client, db, shop):
    login(client, "staff@example.com")
    before = db.query(CustomerNote).count()
    res = client.post("/api/ai/note-draft", json={"customer_id": str(shop["customer"].id), "text": "sq 30kg 膝内側"})
    assert res.json()["items"][0]["content"] == "sq 30kg 膝内側"
    assert db.query(CustomerNote).count() == before


def test_follow_up_message_inserts_name(client, db, shop, monkeypatch):
    monkeypatch.setattr(get_settings(), "tsuzuri_fake_ai", True)
    login(client, "staff@example.com")
    res = client.post(
        "/api/ai/follow-up-message",
        json={"customer_id": str(shop["customer"].id), "reason": "interval_overdue", "tone": "polite"},
    )
    assert res.json()["message"].startswith("［Tsuzuri］山田 花子様") or "山田 花子様" in res.json()["message"]
    bad = client.post("/api/ai/follow-up-message", json={"customer_id": str(shop["customer"].id), "reason": "x"})
    assert bad.status_code == 422


def test_report_comment_rejects_invented_numbers(db, shop, monkeypatch):
    report = reports.sales_report(db, shop["store"].id, jst_today() - timedelta(days=6), jst_today())
    monkeypatch.setattr(get_settings(), "tsuzuri_fake_ai", True)

    def fake_generate(db, call, schema, fake=None):
        return schema(comment="売上は 987,654円 に増えました。")

    monkeypatch.setattr(tasks.client, "generate", fake_generate)
    result = tasks.report_comment(db, shop["admin"], report)
    assert result["source"] == "template" and "987,654" not in result["comment"]


def test_report_comment_restores_staff_aliases(db, shop, monkeypatch):
    report = {
        "from": "2026-11-01",
        "to": "2026-11-07",
        "total": 10000,
        "visit_sales": 10000,
        "no_show_revenue": 0,
        "expired_revenue": 0,
        "visit_count": 2,
        "previous": {"total": 5000, "visit_count": 1},
        "change": {"total": 100.0},
        "by_plan": [{"name": "10回券", "amount": 10000, "count": 2}],
        "by_staff": [{"name": "佐藤", "amount": 10000, "count": 2}],
        "previous_by_plan": [],
        "previous_by_staff": [],
    }
    monkeypatch.setattr(get_settings(), "tsuzuri_fake_ai", True)
    monkeypatch.setattr(
        tasks.client,
        "generate",
        lambda db, call, schema, fake=None: schema(comment="スタッフAの担当が伸び、+100.0%でした。"),
    )
    result = tasks.report_comment(db, shop["admin"], report)
    assert result["source"] == "ai" and "佐藤" in result["comment"]
