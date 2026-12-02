from __future__ import annotations

import json
import unicodedata
from dataclasses import dataclass, replace
from pathlib import Path
from statistics import mean
from tempfile import TemporaryDirectory
from typing import Any

from tabulate import tabulate

from agent_advanced import AdvancedAgent
from agent_baseline import BaselineAgent
from config import load_config
from memory_store import estimate_tokens


@dataclass
class BenchmarkRow:
    agent_name: str
    agent_tokens_only: int
    prompt_tokens_processed: int
    recall_score: float
    response_quality: float
    memory_growth_bytes: int
    compactions: int


def load_conversations(path: Path) -> list[dict[str, Any]]:
    with path.open(encoding="utf-8") as data_file:
        return json.load(data_file)


def _normalize(text: str) -> str:
    return unicodedata.normalize("NFC", text).casefold()


def _matched_facts(answer: str, expected: list[str]) -> int:
    text = _normalize(answer)
    return sum(bool(fact) and _normalize(fact) in text for fact in expected)


def recall_points(answer: str, expected: list[str]) -> float:
    matches = _matched_facts(answer, expected)
    if matches == 0:
        return 0.0
    return 1.0 if matches == len(expected) else 0.5


def heuristic_quality(answer: str, expected: list[str]) -> float:
    """Award up to four points for coverage and one for a concise match."""
    matches = _matched_facts(answer, expected)
    if matches == 0:
        return 0.0
    return 4.0 * matches / len(expected) + (1.0 if estimate_tokens(answer) <= 80 else 0.0)


def run_agent_benchmark(agent_name: str, agent, conversations: list[dict[str, Any]], config) -> BenchmarkRow:
    """Evaluate a configured agent, querying recall immediately after each conversation."""
    user_ids = dict.fromkeys(conversation["user_id"] for conversation in conversations)
    initial_bytes = sum(agent.memory_file_size(user_id) for user_id in user_ids)
    threads = []
    recalls = []
    qualities = []

    for index, conversation in enumerate(conversations, start=1):
        user_id = conversation["user_id"]
        thread_id = f"training-{index}"
        threads.append(thread_id)
        for message in conversation["turns"]:
            agent.reply(user_id, thread_id, message)

        for question_index, recall in enumerate(conversation["recall_questions"], start=1):
            recall_thread = f"recall-{index}-{question_index}"
            threads.append(recall_thread)
            answer = agent.reply(user_id, recall_thread, recall["question"])["response"]
            expected = recall["expected_contains"]
            recalls.append(recall_points(answer, expected))
            qualities.append(heuristic_quality(answer, expected))

    return BenchmarkRow(
        agent_name=agent_name,
        agent_tokens_only=sum(agent.token_usage(thread) for thread in threads),
        prompt_tokens_processed=sum(agent.prompt_token_usage(thread) for thread in threads),
        recall_score=mean(recalls) if recalls else 0.0,
        response_quality=mean(qualities) if qualities else 0.0,
        memory_growth_bytes=sum(agent.memory_file_size(user_id) for user_id in user_ids) - initial_bytes,
        compactions=sum(agent.compaction_count(thread) for thread in threads),
    )


def format_rows(rows: list[BenchmarkRow]) -> str:
    headers = (
        "Agent",
        "Agent tokens only",
        "Prompt tokens processed",
        "Cross-session recall",
        "Response quality",
        "Memory growth (bytes)",
        "Compactions",
    )
    records = [
        (
            row.agent_name,
            row.agent_tokens_only,
            row.prompt_tokens_processed,
            row.recall_score,
            row.response_quality,
            row.memory_growth_bytes,
            row.compactions,
        )
        for row in rows
    ]
    return tabulate(records, headers=headers, tablefmt="github", floatfmt=".3f")


def main() -> None:
    config = load_config(Path(__file__).resolve().parents[2])
    suites = (
        ("Standard benchmark", "conversations.json"),
        ("Long-Context Stress benchmark", "advanced_long_context.json"),
    )
    for index, (title, dataset) in enumerate(suites):
        conversations = load_conversations(config.data_dir / dataset)
        with TemporaryDirectory(prefix="day18-memory-") as state_dir:
            suite_config = replace(config, state_dir=Path(state_dir), live_mode=False)
            baseline = BaselineAgent(suite_config, force_offline=True)
            advanced = AdvancedAgent(suite_config, force_offline=True)
            rows = [
                run_agent_benchmark(agent_name, agent, conversations, suite_config)
                for agent_name, agent in (("Baseline", baseline), ("Advanced", advanced))
            ]
            if index:
                print()
            print(f"{title}\n{format_rows(rows)}")


if __name__ == "__main__":
    main()
