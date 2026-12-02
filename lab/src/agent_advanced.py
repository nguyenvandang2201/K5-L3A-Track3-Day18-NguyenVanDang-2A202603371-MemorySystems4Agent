from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from config import LabConfig, load_config
from memory_store import (
    CompactMemoryManager,
    UserProfileStore,
    estimate_tokens,
    extract_profile_updates,
    facts_from_messages,
    profile_facts,
    recall_fields,
    recall_response,
    scoped_thread_id,
)


@dataclass
class AgentContext:
    user_id: str
    memory_path: str


class AdvancedAgent:
    """Offline agent with recent messages, compact history and a persistent profile."""

    def __init__(self, config: LabConfig | None = None, force_offline: bool = False) -> None:
        self.config = config or load_config()
        self.force_offline = force_offline
        self.profile_store = UserProfileStore(self.config.state_dir / "profiles")
        self.compact_memory = CompactMemoryManager(
            threshold_tokens=self.config.compact_threshold_tokens,
            keep_messages=self.config.compact_keep_messages,
        )
        self.thread_tokens: dict[str, int] = {}
        self.thread_prompt_tokens: dict[str, int] = {}
        self.thread_sessions: dict[str, set[str]] = {}
        self.langchain_agent = None

    def reply(self, user_id: str, thread_id: str, message: str) -> dict[str, Any]:
        return self._reply_offline(user_id, thread_id, message)

    def token_usage(self, thread_id: str) -> int:
        return self.thread_tokens.get(thread_id, 0)

    def prompt_token_usage(self, thread_id: str) -> int:
        return self.thread_prompt_tokens.get(thread_id, 0)

    def memory_file_size(self, user_id: str) -> int:
        return self.profile_store.file_size(user_id)

    def compaction_count(self, thread_id: str) -> int:
        return sum(
            self.compact_memory.compaction_count(key) for key in self.thread_sessions.get(thread_id, ())
        )

    def _reply_offline(self, user_id: str, thread_id: str, message: str) -> dict[str, Any]:
        session_id = scoped_thread_id(user_id, thread_id)
        self.profile_store.update_facts(user_id, extract_profile_updates(message))

        # With zero retained messages use the pre-append context and the full
        # incoming message, then compact that message for subsequent turns.
        if self.compact_memory.keep_messages == 0:
            prompt_tokens = self._estimate_prompt_context_tokens(user_id, thread_id) + estimate_tokens(message)
            response = self._offline_response(user_id, thread_id, message)
            self.compact_memory.append(session_id, "user", message)
        else:
            self.compact_memory.append(session_id, "user", message)
            prompt_tokens = self._estimate_prompt_context_tokens(user_id, thread_id)
            response = self._offline_response(user_id, thread_id, message)

        self.compact_memory.append(session_id, "assistant", response)
        self.thread_sessions.setdefault(thread_id, set()).add(session_id)
        self.thread_tokens[thread_id] = self.token_usage(thread_id) + estimate_tokens(message) + estimate_tokens(response)
        self.thread_prompt_tokens[thread_id] = self.prompt_token_usage(thread_id) + prompt_tokens
        return {"response": response, "prompt_tokens": prompt_tokens, "mode": "offline"}

    def _estimate_prompt_context_tokens(self, user_id: str, thread_id: str) -> int:
        context = self.compact_memory.context(scoped_thread_id(user_id, thread_id))
        profile = self.profile_store.read_text(user_id)
        return (
            estimate_tokens(profile)
            + estimate_tokens(context["summary"])
            + sum(estimate_tokens(message["content"]) for message in context["messages"])
        )

    def _offline_response(self, user_id: str, thread_id: str, message: str) -> str:
        fields = recall_fields(message)
        if not fields:
            return recall_response(fields, {})
        context = self.compact_memory.context(scoped_thread_id(user_id, thread_id))
        facts = profile_facts(context["summary"])
        facts.update(facts_from_messages(context["messages"]))
        facts.update(profile_facts(self.profile_store.read_text(user_id)))
        return recall_response(fields, facts)

    def _maybe_build_langchain_agent(self):
        """Return the optional live agent when available."""
        return None
