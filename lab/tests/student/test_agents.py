from __future__ import annotations

from copy import deepcopy
from dataclasses import replace
from pathlib import Path

import pytest

from agent_advanced import AdvancedAgent
from agent_baseline import BaselineAgent
from config import LabConfig, load_config
from memory_store import CompactMemoryManager, UserProfileStore, estimate_tokens, scoped_thread_id


def make_config(tmp_path: Path) -> LabConfig:
    return replace(
        load_config(tmp_path),
        state_dir=tmp_path / "state",
        compact_threshold_tokens=100,
        compact_keep_messages=2,
    )


def test_user_markdown_read_write_edit(tmp_path: Path) -> None:
    root = tmp_path / "profiles"
    store = UserProfileStore(root)
    assert store.read_text("reader") == ""
    assert store.file_size("reader") == 0
    assert store.write_text("reader", "Trà sen\r\nTrà sen") == root / "reader" / "User.md"
    store.write_text("Reader", "Profile for a different user")
    assert store.edit_text("reader", "Trà sen", "Cà phê") is True
    assert store.edit_text("reader", "missing", "unexpected") is False
    reopened = UserProfileStore(root)
    assert reopened.read_text("reader") == "Cà phê\r\nTrà sen"
    assert reopened.file_size("reader") == len("Cà phê\r\nTrà sen".encode("utf-8"))
    assert reopened.read_text("Reader") == "Profile for a different user"
    with pytest.raises(ValueError):
        store.write_text("..\\outside", "unexpected")


def test_compact_trigger(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    manager = CompactMemoryManager(config.compact_threshold_tokens, config.compact_keep_messages)
    manager.append("long", "user", "Tôi tên là Hạ My.")
    manager.append("short", "user", "Ghi chú của thread khác.")
    turns = [
        {"role": "user", "content": f"Mục {index}. " + "Mô tả dự án kỹ thuật cho tài liệu nội bộ. " * 18}
        for index in range(10)
    ]
    for turn in turns:
        manager.append("long", turn["role"], turn["content"])

    context = manager.context("long")
    assert context["compactions"] >= 2
    assert context["messages"] == turns[-2:]
    assert "Hạ My" in context["summary"]
    assert 0 < estimate_tokens(context["summary"]) < sum(estimate_tokens(t["content"]) for t in turns[:-2])
    assert manager.context("short") == {
        "messages": [{"role": "user", "content": "Ghi chú của thread khác."}],
        "summary": "",
        "compactions": 0,
    }


def test_cross_session_recall(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    baseline = BaselineAgent(config, force_offline=True)
    advanced = AdvancedAgent(config, force_offline=True)
    statement = "Tôi tên là Trà My, đang sống tại Pleiku và đang làm kỹ sư dữ liệu."
    for agent in (baseline, advanced):
        agent.reply("a", "learn", statement)
        assert "Trà My" in agent.reply("a", "learn", "Tôi tên gì?")["response"]
        assert "Trà My" not in agent.reply("b", "learn", "Tôi tên gì?")["response"]
    assert "Trà My" not in baseline.reply("a", "fresh", "Tôi tên gì?")["response"]
    before = advanced.profile_store.read_text("a")
    assert "Pleiku" in before and "kỹ sư dữ liệu" in before

    advanced.reply("a", "learn", "Tôi đã dọn nhà từ Pleiku đến Buôn Ma Thuột. Tôi chuyển sang làm quản trị hệ thống.")
    advanced.reply("a", "learn", "Tôi đang ở Hội An để đi họp. Lập trình viên chỉ là câu đùa.")
    advanced.reply("a", "learn", "Tôi đang làm bài báo cáo. Nếu tôi nói: tôi sống tại Hà Nội.")
    advanced.reply("a", "questions", "Tôi đang sống ở Pleiku phải không?")
    reopened = AdvancedAgent(config, force_offline=True)
    answer = reopened.reply("a", "fresh", "Cho tôi biết tên, nơi ở và nghề hiện tại của tôi.")["response"]
    profile = reopened.profile_store.read_text("a")
    for current in ("Trà My", "Buôn Ma Thuột", "quản trị hệ thống"):
        assert current in answer and current in profile
    for stale in ("Pleiku", "Hội An", "Hà Nội", "kỹ sư dữ liệu", "Lập trình viên", "bài báo cáo"):
        assert stale not in answer and stale not in profile
    assert reopened.memory_file_size("b") == 0


@pytest.mark.parametrize(
    ("message", "location", "profession"),
    [
        pytest.param("Bạn có nghĩ mình ở Nha Trang không", "Pleiku", "kế toán", id="question-without-mark"),
        pytest.param("Bạn có nghĩ mình ở Nha Trang", "Pleiku", "kế toán", id="question-without-ending-particle"),
        pytest.param("Mình đang sống ở Huế không", "Pleiku", "kế toán", id="direct-question-without-mark"),
        pytest.param("Mình nói đùa thôi, mình làm phi hành gia.", "Pleiku", "kế toán", id="joke-before-claim"),
        pytest.param("Mình làm phi hành gia. Đùa thôi.", "Pleiku", "kế toán", id="joke-next-sentence"),
        pytest.param("Mình làm phi hành gia, mình chỉ nói đùa thôi.", "Pleiku", "kế toán", id="joke-same-sentence"),
        pytest.param('An bảo: "Mình ở Huế".', "Pleiku", "kế toán", id="reported-speech"),
        pytest.param("Mình đang ở Nha Trang để họp với khách hàng.", "Pleiku", "kế toán", id="meeting"),
        pytest.param("Mình đang ở Nha Trang để tham gia hội thảo.", "Pleiku", "kế toán", id="conference"),
        pytest.param(
            "Mình không còn sống ở Pleiku nữa mà đang sống ở Buôn Ma Thuột.",
            "Buôn Ma Thuột", "kế toán", id="correct-location-without-repeated-subject",
        ),
        pytest.param(
            "Mình không còn làm kế toán mà giờ làm thủ thư.",
            "Pleiku", "thủ thư", id="correct-profession-without-repeated-subject",
        ),
        pytest.param(
            "Trước đây mình ở Pleiku, nhưng giờ mình sống ở Buôn Ma Thuột.",
            "Buôn Ma Thuột", "kế toán", id="past-and-current-location",
        ),
        pytest.param(
            'An nói: “Mình làm phi hành gia”. Mình đang sống ở “Buôn Ma Thuột”.',
            "Buôn Ma Thuột", "kế toán", id="reported-speech-followed-by-a-fact",
        ),
        pytest.param(
            "Mình không ở Pleiku nữa, giờ ở Đồng Hới.",
            "Đồng Hới", "kế toán", id="short-correction-without-repeated-subject",
        ),
        pytest.param(
            "Mình làm phi hành gia. Đùa thôi. Mình đang sống ở Buôn Ma Thuột.",
            "Buôn Ma Thuột", "kế toán", id="joke-followed-by-a-fact",
        ),
        pytest.param("Mình làm kỹ sư hàng không.", "Pleiku", "kỹ sư hàng không", id="affirmation-ending-in-khong"),
    ],
)
def test_correction_and_noise_after_restart(tmp_path: Path, message: str, location: str, profession: str) -> None:
    config = make_config(tmp_path)
    agent = AdvancedAgent(config, force_offline=True)
    agent.reply("reader", "learn", "Mình đang sống ở Pleiku. Mình làm kế toán.")
    agent.reply("reader", "update", message)

    restarted = AdvancedAgent(config, force_offline=True)
    answer = restarted.reply("reader", "fresh", "Nơi ở và nghề hiện tại của mình là gì?")["response"]
    assert answer == f"Nơi ở hiện tại: {location}. Nghề nghiệp hiện tại: {profession}."
    assert restarted.profile_store.read_text("reader").splitlines() == [
        "# Hồ sơ người dùng",
        f"- Nơi ở hiện tại: {location}",
        f"- Nghề nghiệp hiện tại: {profession}",
    ]


def test_compact_reduces_prompt_load_on_long_thread(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    baseline = BaselineAgent(config, force_offline=True)
    advanced = AdvancedAgent(config, force_offline=True)
    statement = "Tôi tên là Thảo Vy."
    baseline.reply("reader", "long", statement)
    advanced.reply("reader", "long", statement)
    for index in range(20):
        message = f"Bản ghi {index}. " + "Mô tả quy trình bàn giao hệ thống và cách kiểm tra dữ liệu. " * 12
        baseline.reply("reader", "long", message)
        advanced.reply("reader", "long", message)

    assert advanced.compaction_count("long") > 0
    assert 0 < advanced.prompt_token_usage("long") < baseline.prompt_token_usage("long")
    profile = advanced.profile_store.read_text("reader")
    question = "Tôi tên gì?"
    first_recall = advanced.reply("reader", "fresh", question)
    assert "Thảo Vy" in first_recall["response"]
    assert first_recall["prompt_tokens"] == estimate_tokens(profile) + estimate_tokens(question)

    # Rebuild the context as it exists before the agent appends its response.
    snapshot = deepcopy(advanced.compact_memory)
    session = scoped_thread_id("reader", "long")
    snapshot.append(session, "user", question)
    context = snapshot.context(session)
    assert context["summary"]
    assert context["messages"][-1]["content"] == question
    expected = (
        estimate_tokens(profile)
        + estimate_tokens(context["summary"])
        + sum(estimate_tokens(item["content"]) for item in context["messages"])
    )
    previous = advanced.prompt_token_usage("long")
    assert advanced.reply("reader", "long", question)["prompt_tokens"] == expected
    assert advanced.prompt_token_usage("long") == previous + expected
