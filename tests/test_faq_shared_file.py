"""서버 프로세스가 여러 개일 때 FAQ 수정이 사라지거나 옛 답이 남지 않는지 확인한다."""

import json
import multiprocessing
import os

import pytest

from src.ab_testing import ABTestManager
from src.auto_faq_pipeline import AutoFAQPipeline
from src.faq_diff import FAQDiffEngine
from src.faq_manager import FAQManager


def _item(faq_id, answer="답"):
    return {"id": faq_id, "category": "GENERAL", "question": f"{faq_id} 질문", "answer": answer}


def _ids(path):
    return [it["id"] for it in json.loads(path.read_text(encoding="utf-8"))["items"]]


@pytest.fixture
def faq_path(tmp_path):
    path = tmp_path / "faq.json"
    path.write_text(json.dumps({"items": [_item("A")]}, ensure_ascii=False), encoding="utf-8")
    return path


def _manager(path):
    return FAQManager(str(path), str(path.parent / "history.db"))


def _add_items(path, prefix, barrier):
    manager = _manager(path)
    barrier.wait()
    for i in range(20):
        manager.create(_item(f"{prefix}{i}"))


def test_edit_by_another_manager_is_kept(faq_path):
    first, second = _manager(faq_path), _manager(faq_path)
    first.update("A", _item("A", "고친 답"))
    second.create(_item("B"))

    assert _ids(faq_path) == ["A", "B"]
    assert second.get("A")["answer"] == "고친 답"
    assert [it["id"] for it in first.list_all()] == ["A", "B"]


def test_concurrent_processes_do_not_lose_items(faq_path):
    ctx = multiprocessing.get_context("spawn")
    barrier = ctx.Barrier(3)
    workers = [ctx.Process(target=_add_items, args=(faq_path, p, barrier)) for p in ("X", "Y", "Z")]
    for w in workers:
        w.start()
    for w in workers:
        w.join(60)
    assert [w.exitcode for w in workers] == [0, 0, 0]
    assert len(_ids(faq_path)) == 61


def test_failed_save_leaves_nothing_behind(faq_path, monkeypatch):
    manager = _manager(faq_path)

    def fail(*_args):
        raise OSError("disk full")

    with monkeypatch.context() as m:
        m.setattr(os, "replace", fail)
        with pytest.raises(OSError):
            manager.create(_item("B"))
    assert _ids(faq_path) == ["A"]
    assert manager.get("B") is None
    assert not list(faq_path.parent.glob("*.tmp"))


def test_pipeline_and_ab_test_writes_are_kept(faq_path, tmp_path):
    manager = _manager(faq_path)
    pipeline = AutoFAQPipeline(None, faq_path=str(faq_path))
    pipeline._add_to_faq_json(_item("AUTO_1"))
    pipeline.close()

    ab = ABTestManager(db_path=str(tmp_path / "ab.db"), faq_path=str(faq_path))
    test = ab.create_test("t", "A", [{"name": "v1", "answer": "이긴 답"}, {"name": "v2", "answer": "진 답"}])
    ab.get_winner = lambda _id: {
        "variant": {"name": "v1", "answer": "이긴 답"}, "significant": True, "confidence": 0.99,
    }
    ab.apply_winner(test["id"])

    manager.create(_item("B"))
    assert _ids(faq_path) == ["A", "AUTO_1", "B"]
    assert manager.get("A")["answer"] == "이긴 답"


def test_rollback_with_bad_snapshot_keeps_current_faq(faq_path, tmp_path):
    manager = _manager(faq_path)
    engine = FAQDiffEngine(manager, snapshot_db_path=str(tmp_path / "snap.db"))
    engine._get_snapshot_items = lambda _id: [_item("A"), {"id": "B", "category": "GENERAL"}]
    with pytest.raises(ValueError):
        engine.rollback_to(1)
    assert _ids(faq_path) == ["A"]


@pytest.fixture
def live_faq():
    """실제 faq.json을 고친 뒤 원래대로 돌려놓는다."""
    from src.faq_file import edit_faq_file
    import web_server

    path = os.path.join(web_server.BASE_DIR, "data", "faq.json")
    with open(path, encoding="utf-8") as f:
        original = f.read()
    web_server.app.config["TESTING"] = True
    with web_server.app.test_client() as client:
        yield client, lambda: edit_faq_file(path)
    with open(path, "w", encoding="utf-8") as f:
        f.write(original)


def test_server_answers_with_faq_changed_by_another_process(live_faq):
    client, edit = live_faq
    with edit() as data:
        item = data["items"][0]
        item["answer"] = "다른 프로세스가 고친 답"
        item.pop("answer_long", None)
        question = item["question"]

    answer = client.post("/api/chat", json={"query": question}).get_json()["answer"]
    assert "다른 프로세스가 고친 답" in answer


def test_unfinished_draft_is_not_served(live_faq):
    client, edit = live_faq
    from src.faq_recommender import DRAFT_ANSWER
    with edit() as data:
        data["items"].append({**_item("AUTO_9999", DRAFT_ANSWER), "question": "초안 상태인 질문입니다"})

    ids = [it["id"] for it in client.get("/api/faq").get_json()["items"]]
    assert ids and "AUTO_9999" not in ids
