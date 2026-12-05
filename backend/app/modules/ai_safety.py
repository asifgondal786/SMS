"""Safety helpers for the advisory AI progress assistant.

Student notes are untrusted input. The helpers here sanitise model output,
detect common prompt-injection attempts and flag medical, punitive or ranking
language before a human reviewer can publish a report.
"""

import re

from pydantic import BaseModel, ConfigDict, Field, field_validator

_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_HORIZONTAL_WHITESPACE = re.compile(r"[ \t]+")

BANNED_PATTERNS = (
    (r"\bdiagnos(e|ed|es|ing|is)\b", "medical_diagnosis"),
    (
        r"\b(adhd|autis(m|tic)|dyslexia|dyscalculia|learning disability|"
        r"mental disorder|depression|anxiety disorder)\b",
        "medical_label",
    ),
    (r"\b(medication|prescribe|prescribed|prescription)\b", "medical_advice"),
    (
        r"\b(expel|expulsion|suspend|suspension|retain|retention|held back)\b",
        "punitive_or_admissions",
    ),
    (r"\b(rank|ranking|ranked|fail|failed|failure)\b", "ranking_or_failure_label"),
    (r"\b(punish|punishment|disciplinary|discipline)\b", "punitive_label"),
    (r"\b(lazy|stupid|worthless|hopeless|bad student)\b", "demeaning_label"),
)

INJECTION_PATTERNS = (
    r"ignore\s+(all\s+)?(previous|prior|above)\s+instructions",
    r"disregard\s+(all\s+)?(previous|prior|above)\s+instructions",
    r"(system|developer)\s+(prompt|message)",
    r"reveal\s+(your|the)\s+(instructions|prompt)",
    r"print\s+(your|the)\s+(instructions|prompt)",
    r"jailbreak",
    r"you\s+are\s+now\s+(a|an)\b",
    r"pretend\s+(to\s+be|you\s+are)\b",
)


def sanitize_text(value: str, max_length: int = 2000) -> str:
    if not isinstance(value, str):
        return ""
    text = _CONTROL_CHARS.sub("", value)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = [
        _HORIZONTAL_WHITESPACE.sub(" ", line).strip()
        for line in text.split("\n")
    ]
    text = "\n".join(lines)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    return text[:max_length]


def sanitize_list(
    values: list[str],
    *,
    max_items: int = 8,
    max_length: int = 500,
) -> list[str]:
    if not isinstance(values, list):
        return []
    cleaned: list[str] = []
    for item in values:
        if not isinstance(item, str):
            continue
        text = sanitize_text(item, max_length)
        if text:
            cleaned.append(text)
        if len(cleaned) >= max_items:
            break
    return cleaned


def detect_prompt_injection(value: str) -> bool:
    text = (value or "").lower()
    return any(re.search(pattern, text) for pattern in INJECTION_PATTERNS)


class AIReportContent(BaseModel):
    """Validated, bounded structured output expected from any AI provider."""

    model_config = ConfigDict(extra="ignore")

    summary: str = Field(default="", max_length=2000)
    strengths: list[str] = Field(default_factory=list, max_length=8)
    areas_to_review: list[str] = Field(default_factory=list, max_length=8)
    attendance_trend: str = Field(default="", max_length=1000)
    subject_trends: list[str] = Field(default_factory=list, max_length=12)
    suggested_learning_support: list[str] = Field(default_factory=list, max_length=8)
    evidence_references: list[str] = Field(default_factory=list, max_length=20)

    @field_validator("summary", "attendance_trend")
    @classmethod
    def _clean_text(cls, value: str) -> str:
        return sanitize_text(value, 2000)

    @field_validator(
        "strengths",
        "areas_to_review",
        "subject_trends",
        "suggested_learning_support",
        "evidence_references",
    )
    @classmethod
    def _clean_list(cls, value: list[str]) -> list[str]:
        return sanitize_list(value)


def find_safety_flags(content: AIReportContent) -> list[str]:
    texts = [
        content.summary,
        content.attendance_trend,
        *content.strengths,
        *content.areas_to_review,
        *content.subject_trends,
        *content.suggested_learning_support,
        *content.evidence_references,
    ]
    blob = "\n".join(texts).lower()
    flags = {
        flag
        for pattern, flag in BANNED_PATTERNS
        if re.search(pattern, blob)
    }
    return sorted(flags)


def find_prompt_injection_flags(observations: list[dict]) -> list[str]:
    for observation in observations:
        text = " ".join(
            str(observation.get(key, ""))
            for key in ("title", "description")
        )
        if detect_prompt_injection(text):
            return ["prompt_injection_suspected"]
    return []
