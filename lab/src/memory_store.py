from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import RLock
from typing import TypedDict

from vi_text import normalize_text, split_sentences

PROFILE_FIELDS = {
    "name": "Tên",
    "location": "Nơi ở hiện tại",
    "profession": "Nghề nghiệp hiện tại",
    "response_style": "Style trả lời mong muốn",
    "interests": "Mối quan tâm kỹ thuật",
    "favorite_drink": "Đồ uống yêu thích",
    "favorite_food": "Món ăn yêu thích",
    "pet": "Thú cưng",
}
_PROFILE_KEYS = {label: key for key, label in PROFILE_FIELDS.items()}
_PROFILE_LOCK = RLock()
_WINDOWS_DEVICE = re.compile(r"con|prn|aux|nul|com[0-9]|lpt[0-9]")


def estimate_tokens(text: str) -> int:
    """Estimate one token per four normalized characters, rounded up."""
    return (len(normalize_text(text)) + 3) // 4


@dataclass
class UserProfileStore:
    root_dir: Path

    def path_for(self, user_id: str) -> Path:
        if not user_id or user_id in {".", ".."} or re.search(r"[/\\:\x00-\x1f\x7f]", user_id):
            raise ValueError("User ID must be a single safe path component.")

        # Preserve ordinary IDs and use a distinct, reversible encoding for IDs
        # that could alias on a case-insensitive or Unicode-normalizing volume.
        folder = user_id
        if not re.fullmatch(r"[a-z0-9_-]+", folder) or _WINDOWS_DEVICE.fullmatch(folder):
            folder = "~" + user_id.encode("utf-8").hex()
        path = self.root_dir.resolve() / folder / "User.md"
        if path.resolve() != path:
            raise ValueError("Profile paths must not redirect through a link.")
        return path

    def read_text(self, user_id: str) -> str:
        try:
            with self.path_for(user_id).open(encoding="utf-8", newline="") as profile:
                return profile.read()
        except FileNotFoundError:
            return ""

    def write_text(self, user_id: str, content: str) -> Path:
        path = self.path_for(user_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        with _PROFILE_LOCK:
            with NamedTemporaryFile(dir=path.parent, delete=False) as target:
                temporary = Path(target.name)
            try:
                temporary.write_bytes(content.encode("utf-8"))
                temporary.replace(path)
            finally:
                temporary.unlink(missing_ok=True)
        return path

    def edit_text(self, user_id: str, search_text: str, replacement: str) -> bool:
        with _PROFILE_LOCK:
            text = self.read_text(user_id)
            if not search_text or search_text not in text:
                return False
            self.write_text(user_id, text.replace(search_text, replacement, 1))
            return True

    def file_size(self, user_id: str) -> int:
        try:
            return self.path_for(user_id).stat().st_size
        except FileNotFoundError:
            return 0

    def update_facts(self, user_id: str, updates: dict[str, str]) -> None:
        """Read the latest profile and replace the supplied fields."""
        with _PROFILE_LOCK:
            text = self.read_text(user_id)
            facts, notes = _read_profile(text)
            if any(facts.get(key) != value for key, value in updates.items()):
                facts.update(updates)
                lines = ["# Hồ sơ người dùng", *_fact_lines(facts)]
                lines.extend(line for line in notes if line.strip() and line != lines[0])
                self.write_text(user_id, "\n".join(lines) + "\n")


def _read_profile(text: str) -> tuple[dict[str, str], list[str]]:
    facts = {}
    notes = []
    for line in text.splitlines():
        label, separator, value = line.removeprefix("- ").partition(": ")
        key = _PROFILE_KEYS.get(label)
        if separator and key and value.strip():
            facts[key] = value.strip()
        else:
            notes.append(line)
    return facts, notes


def profile_facts(text: str) -> dict[str, str]:
    return _read_profile(text)[0]


def _fact_lines(facts: dict[str, str]) -> list[str]:
    return [f"- {label}: {facts[key]}" for key, label in PROFILE_FIELDS.items() if key in facts]


_SELF = r"(?:mình|tôi|tớ|em)"
_TIME = r"(?:(?:bây giờ|hiện tại|hiện|giờ|vẫn|đang|đã|mới)\s+)*"
_SUBJECT = rf"(?:\b{_SELF}\s+|(?:,\s*|\b(?:và|nhưng)\s+)(?=(?:đang|hiện|giờ|bây giờ)\b))"
_RESIDENCE = r"(?:sống|sinh sống|cư trú|định cư)"
_LOCATION_FIELD = rf"(?:nơi|chỗ)\s+ở(?:\s+hiện tại)?(?:\s+(?:của\s+)?{_SELF})?"
_JOB_FIELD = rf"(?:nghề(?:\s+nghiệp)?|công việc)(?:\s+hiện tại)?(?:\s+(?:của\s+)?{_SELF})?"
_VALUE = r"(?P<value>[^,;!?]+)"
_CORRECTION_PIVOT = (
    r"(?:(?:\s+nữa)?\s*,\s*(?:(?:mà|nhưng|và)\s+)?|"
    r"(?:\s+nữa)?\s+(?:mà|nhưng|và)\s+|\s+nữa\s+)"
)
_FACT_PATTERNS = {
    "name": (
        rf"\b{_SELF}\s+tên(?:\s+là)?\s+{_VALUE}",
        rf"\btên\s+(?:của\s+)?{_SELF}\s+là\s+{_VALUE}",
        rf"\b(?:hãy\s+)?gọi\s+{_SELF}\s+là\s+{_VALUE}",
    ),
    "location": (
        rf"{_SUBJECT}{_TIME}(?:{_RESIDENCE}\s+)?(?:ở|tại)\s+{_VALUE}",
        rf"\b{_SELF}\s+{_TIME}(?:chuyển\s+(?:nhà|chỗ ở)|dọn(?:\s+nhà)?)\s+(?:từ\s+[^,;]+?\s+)?"
        rf"(?:sang|về|đến)\s+(?:{_RESIDENCE}\s+(?:ở|tại)\s+)?{_VALUE}",
        rf"\b{_SELF}\s+{_TIME}chuyển\s+(?:(?:về|đến)\s+|sang\s+{_RESIDENCE}\s+(?:ở|tại)\s+){_VALUE}",
        rf"\b{_LOCATION_FIELD}\s+(?:{_TIME}là|{_TIME}(?:cập nhật|chuyển|đổi)\s+từ\s+.+?\s+sang)\s+{_VALUE}",
        rf"\b{_SELF}\s+{_TIME}không(?:\s+còn)?\s+(?:{_RESIDENCE}\s+)?(?:ở|tại)\s+[^,;]+?"
        rf"{_CORRECTION_PIVOT}{_TIME}(?:{_RESIDENCE}\s+)?(?:ở|tại)\s+{_VALUE}",
    ),
    "profession": (
        rf"{_SUBJECT}{_TIME}(?:chuyển sang\s+)?làm\s+(?:nghề\s+)?"
        rf"(?!việc\b|ở\b|tại\b|cho\b|bài\b|báo cáo\b(?!\s+viên\b)|đồ án\b|dự án\b|"
        rf"thử\b|xong\b|nốt\b){_VALUE}",
        rf"\b{_SELF}\s+{_TIME}là\s+(?=(?:một\s+)?(?:kỹ sư|bác sĩ|giáo viên|lập trình viên|"
        rf"nhân viên|chuyên viên|kiến trúc sư|điều dưỡng|quản lý)\b){_VALUE}",
        rf"\b{_JOB_FIELD}\s+(?:thì\s+)?{_TIME}là\s+{_VALUE}",
        rf"\b{_SELF}\s+(?:không còn|đã thôi|đã nghỉ)\s+làm\s+.+?"
        rf"{_CORRECTION_PIVOT}{_TIME}(?:chuyển sang(?:\s+làm)?|làm)\s+{_VALUE}",
    ),
    "favorite_drink": (
        rf"\b(?:đồ uống|thức uống)\s+(?:ưa|yêu)\s+thích(?:\s+(?:của\s+)?{_SELF})?\s+là\s+{_VALUE}",
        rf"\b{_SELF}\s+{_TIME}(?:rất\s+)?thích\s+uống\s+{_VALUE}",
    ),
    "favorite_food": (
        rf"\bmón(?:\s+ăn)?\s+(?:ưa|yêu)\s+thích(?:\s+(?:của\s+)?{_SELF})?\s+là\s+{_VALUE}",
        rf"\b{_SELF}\s+{_TIME}(?:rất\s+)?thích\s+ăn\s+{_VALUE}",
    ),
    "pet": (
        rf"\b{_SELF}\s+{_TIME}nuôi\s+{_VALUE}",
        rf"\bthú\s+cưng\s+(?:của\s+)?{_SELF}\s+là\s+{_VALUE}",
    ),
    "interests": (
        rf"\b{_SELF}\s+{_TIME}(?:rất\s+)?(?:quan tâm(?:\s+nhiều)?\s+(?:đến|tới)|đam mê|thích)"
        r"\s+(?!ăn\b|uống\b|câu trả lời\b|cách\b|kiểu\b|style\b)(?P<value>[^;!?]+)",
        rf"\bmối quan tâm(?:\s+(?:chính|kỹ thuật))*\s+(?:của\s+)?{_SELF}\s+là\s+(?P<value>[^;!?]+)",
    ),
}
_FACT_PATTERNS = {
    key: tuple(re.compile(pattern, re.IGNORECASE) for pattern in patterns)
    for key, patterns in _FACT_PATTERNS.items()
}
_QUESTION = re.compile(
    r"\?|(?:^|\s)(?:phải không|đúng không|là gì|tên gì|nghề gì|ở đâu|con gì|"
    r"gì nhỉ|như thế nào|thế nào)(?:$|[\s.!?])"
    r"|^bạn\s+có\s+(?:nghĩ|đoán|biết|nhớ|thấy)\b"
    rf"|\b(?:{_SELF}\s+có|bạn\s+(?:nghĩ|đoán|biết|nhớ|thấy)|"
    rf"{_SELF}\s+{_TIME}(?:{_RESIDENCE}\s+)?(?:ở|tại))\b.+\s+(?:không|chưa|à|hả|ư)[.!…]*$",
    re.IGNORECASE,
)
_RECALL_COMMAND = re.compile(r"^(?:hãy\s+)?(?:nhắc lại|tóm tắt|nói lại|cho (?:mình|tôi|tớ|em) biết)\b",
                             re.IGNORECASE)
_NOISE = re.compile(r"\b(?:nếu|giả sử|ví dụ|lúc đầu|trước đây|chỉ là|đùa|tin đồn|nghe nói|"
                    r"đang cân nhắc|có thể sẽ|định sẽ)\b", re.IGNORECASE)
_JOKE_NOTE = (
    rf"(?:(?:{_SELF}\s+)?(?:chỉ\s+)?(?:nói\s+)?đùa(?:\s+thôi)?|"
    r"(?:đó|đấy|vừa rồi)\s+chỉ\s+là\s+(?:câu\s+)?đùa)"
)
_JOKE_INTRO = re.compile(rf"^{_JOKE_NOTE}\s*[,;:]", re.IGNORECASE)
_JOKE_RETRACTION = re.compile(
    rf"(?:^|[,;]\s*(?:nhưng\s+)?){_JOKE_NOTE}(?:\s+(?:mà|nhé))?[.!…]*$",
    re.IGNORECASE,
)
_REPORTED_QUOTE = re.compile(
    r"\b(?:bảo|nói|kể|nhắn|viết|hỏi)(?:\s+(?:rằng|là))?\s*:?\s*"
    r'''(?:"[^"]*"|“[^”]*”|'[^']*'|‘[^’]*’)''',
    re.IGNORECASE,
)
_LOCATION_NOISE = re.compile(
    r"\b(?:đi họp|để họp|du lịch|công tác|thăm bạn|khách sạn|quán cà phê|"
    r"(?:dự|tham dự|tham gia)\s+(?:hội nghị|hội thảo|(?:buổi|cuộc) họp))\b",
    re.IGNORECASE,
)
_CLAUSE_END = (
    r"\s+(?:chứ|nhưng|nữa\b|vì|để|cho\s+(?:team|công ty|startup|một)|"
    r"(?:từ|kể từ)\s+(?:tuần|tháng|hôm|ngày)|và\s+(?=(?:mình|tôi|tớ|em|đang|"
    r"hiện|ở|làm|sống|nuôi|thích|trả lời)\b))"
)
_STYLE = re.compile(
    r"\b(?:hãy\s+trả lời|muốn\s+(?:bạn\s+)?(?:style\s+)?trả lời|thích\s+(?:câu trả lời|"
    r"cách (?:trả lời|giải thích)|kiểu trả lời)|style\s+trả lời(?:\s+(?:là|của|ngắn|chi tiết))|"
    r"giải thích\s+(?:ngắn|chi tiết))\b",
    re.IGNORECASE,
)


def _style_preference(sentence: str) -> str:
    if not _STYLE.search(sentence):
        return ""
    form = re.search(r"\b(\d+)\s*(?:bullets?|gạch đầu dòng)\b", sentence, re.IGNORECASE)
    aspects = []
    if re.search(r"\bngắn(?:\s+gọn)?\b|\bsúc tích\b", sentence, re.IGNORECASE):
        aspects.append("ngắn gọn")
    elif re.search(r"\bchi tiết\b", sentence, re.IGNORECASE):
        aspects.append("chi tiết")
    if form:
        aspects.append(f"{form[1]} bullet")
    elif re.search(r"\b(?:bullet|gạch đầu dòng)\b", sentence, re.IGNORECASE):
        aspects.append("bullet")
    if re.search(r"\bví dụ (?:thực|cụ thể)|\bcó ví dụ\b", sentence, re.IGNORECASE):
        aspects.append("có ví dụ")
    if re.search(r"\btrade-off\b", sentence, re.IGNORECASE):
        aspects.append("so sánh trade-off")
    if re.search(r"\brõ (?:ràng|ý)\b", sentence, re.IGNORECASE):
        aspects.append("rõ ý")
    return ", ".join(aspects)


def _candidate_value(key: str, sentence: str, match: re.Match[str]) -> str:
    before = re.split(r"[,;:]", sentence[: match.start()])[-1]
    value = re.split(_CLAUSE_END, match["value"], maxsplit=1, flags=re.IGNORECASE)[0]
    value = value.strip(" .\"'“”")
    if not value or _NOISE.search(before):
        return ""
    if key == "interests":
        topics = re.split(r"\s*,\s*|\s+và\s+", value, flags=re.IGNORECASE)
        value = ", ".join(
            topic for topic in topics
            if topic and not re.match(r"(?:cách|kiểu|style|câu trả lời)\b", topic, re.IGNORECASE)
        )
    if not value or len(value) > 160 or _NOISE.search(value):
        return ""
    if key == "location":
        clause = re.split(r"[,;]", sentence[match.start("value"):], maxsplit=1)[0]
        if _LOCATION_NOISE.search(clause) or re.fullmatch(
            r"(?:đó|đây|đâu|nhà|trọ|văn phòng)(?:\s.*)?", value, re.IGNORECASE
        ):
            return ""
    if key != "interests":
        value = re.split(r"\s+và\s+", value, maxsplit=1, flags=re.IGNORECASE)[0]
    return value


def extract_profile_updates(message: str) -> dict[str, str]:
    """Extract affirmative statements and prefer the latest value in the text."""
    text = _REPORTED_QUOTE.sub(" ", unicodedata.normalize("NFC", message or ""))
    sentences = split_sentences(text)
    updates = {}
    for index, sentence in enumerate(sentences):
        following = sentences[index + 1] if index + 1 < len(sentences) else ""
        if (
            _QUESTION.search(sentence)
            or _RECALL_COMMAND.search(sentence)
            or _JOKE_INTRO.search(sentence)
            or _JOKE_RETRACTION.search(sentence)
            or _JOKE_RETRACTION.fullmatch(following)
        ):
            continue
        style = _style_preference(sentence)
        if style:
            updates["response_style"] = style
        if re.match(r"^(?:nếu|giả sử)\b", sentence, re.IGNORECASE):
            continue
        for key, patterns in _FACT_PATTERNS.items():
            hits = [match for pattern in patterns for match in pattern.finditer(sentence)]
            for match in sorted(hits, key=lambda item: item.start()):
                value = _candidate_value(key, sentence, match)
                if value:
                    updates[key] = value
    return updates


_REQUEST = re.compile(
    r"\?|(?:^|[,.!]\s*|\b(?:hãy|giúp mình|có thể)\s+)"
    r"(?:nhắc (?:lại|giúp)|nói lại|cho (?:mình|tôi|tớ|em) biết|tóm tắt|bạn (?:có )?(?:nhớ|biết))\b",
    re.IGNORECASE,
)
_QUERY_FIELDS = {
    "name": r"\btên\b|\blà ai\b",
    "location": (
        rf"\b(?:nơi|chỗ)\s+ở\b|\bở đâu\b|\b{_RESIDENCE}\s+(?:ở|tại)\b|"
        rf"\b(?:còn|đang)\s+(?:ở|{_RESIDENCE})\b|\bnơi\s+{_SELF}\s+{_TIME}{_RESIDENCE}\b"
    ),
    "profession": r"\bnghề\b|\bcông việc\b|\blàm gì\b|\bcông tác\b",
    "response_style": r"\bstyle\b|\b(?:trả lời|cách (?:diễn đạt|giải thích))\b",
    "interests": r"\bmối quan tâm\b|\bquan tâm\b|\bsở thích\b|\bđam mê\b|\bthích gì\b",
    "favorite_drink": r"\bđồ uống\b|\bthức uống\b|\buống gì\b",
    "favorite_food": r"\bmón (?:ăn|ưa thích|yêu thích)\b|\băn gì\b",
    "pet": r"\bthú cưng\b|\bnuôi\b",
}


def recall_fields(message: str) -> tuple[str, ...]:
    text = normalize_text(message).casefold()
    if not (_REQUEST.search(text) or _QUESTION.search(text)):
        return ()
    fields = tuple(key for key, pattern in _QUERY_FIELDS.items() if re.search(pattern, text))
    if fields:
        return fields
    if re.search(r"\b(?:về (?:mình|tôi|tớ|em)|nhớ gì)\b", text):
        return tuple(PROFILE_FIELDS)
    return ()


def recall_response(fields: tuple[str, ...], facts: dict[str, str]) -> str:
    if not fields:
        return "Mình đã đọc tin nhắn."
    answers = [f"{PROFILE_FIELDS[key]}: {facts[key]}." for key in fields if key in facts]
    return " ".join(answers) if answers else "Mình chưa có thông tin đó."


def scoped_thread_id(user_id: str, thread_id: str) -> str:
    return json.dumps((user_id, thread_id), ensure_ascii=False)


def facts_from_messages(messages: list[dict[str, str]]) -> dict[str, str]:
    facts = {}
    for message in messages:
        if message["role"] == "user":
            facts.update(extract_profile_updates(message["content"]))
    return facts


def summarize_messages(messages: list[dict[str, str]], max_items: int = 6) -> str:
    return _summarize("", messages, max_items)


def _summarize(summary: str, messages: list[dict[str, str]], max_items: int = 6) -> str:
    facts, notes = _read_profile(summary)
    excerpts = dict.fromkeys(note for note in notes if note.startswith("> "))
    source = [message for message in messages if message["role"] == "user"] or messages
    for message in source:
        content = normalize_text(message["content"])
        if not content:
            continue
        updates = extract_profile_updates(content) if message["role"] == "user" else {}
        if updates:
            facts.update(updates)
        else:
            excerpt = content if len(content) <= 72 else content[:71].rstrip() + "…"
            line = "> " + excerpt
            excerpts.pop(line, None)
            excerpts[line] = None
    lines = _fact_lines(facts)
    if max_items > 0:
        lines.extend(list(excerpts)[-max_items:])
    return "\n".join(lines)


class _ThreadContext(TypedDict):
    messages: list[dict[str, str]]
    summary: str
    compactions: int


@dataclass
class CompactMemoryManager:
    threshold_tokens: int
    keep_messages: int
    state: dict[str, _ThreadContext] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.keep_messages < 0:
            raise ValueError("keep_messages must be nonnegative.")

    def append(self, thread_id: str, role: str, content: str) -> None:
        context = self.state.setdefault(thread_id, {"messages": [], "summary": "", "compactions": 0})
        messages = context["messages"]
        messages.append({"role": role, "content": content})
        older_count = len(messages) - self.keep_messages
        if older_count <= 0:
            return
        tokens = estimate_tokens(context["summary"]) + sum(estimate_tokens(item["content"]) for item in messages)
        if tokens > self.threshold_tokens:
            context["summary"] = _summarize(context["summary"], messages[:older_count])
            del messages[:older_count]
            context["compactions"] += 1

    def context(self, thread_id: str) -> dict[str, object]:
        context = self.state.get(thread_id, {"messages": [], "summary": "", "compactions": 0})
        return {
            "messages": [item.copy() for item in context["messages"]],
            "summary": context["summary"],
            "compactions": context["compactions"],
        }

    def compaction_count(self, thread_id: str) -> int:
        return self.state[thread_id]["compactions"] if thread_id in self.state else 0
