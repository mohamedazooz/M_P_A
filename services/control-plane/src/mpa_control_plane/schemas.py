from datetime import datetime
from typing import Any, Literal
from uuid import UUID
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ProjectCreate(BaseModel):
    slug: str = Field(pattern=r"^[a-z0-9][a-z0-9_-]{0,79}$")
    name: str = Field(min_length=1, max_length=160)
    repository_url: str = Field(min_length=16, max_length=500)
    default_branch: str = Field(default="main", min_length=1, max_length=120)

    @field_validator("repository_url")
    @classmethod
    def validate_repository_url(cls, value: str) -> str:
        parsed = urlsplit(value)
        segments = parsed.path.strip("/").split("/")
        if (
            parsed.scheme != "https"
            or parsed.hostname != "github.com"
            or parsed.username
            or parsed.password
            or parsed.query
            or parsed.fragment
            or len(segments) != 2
            or not all(segments)
        ):
            raise ValueError("Only https://github.com/{owner}/{repo}[.git] repositories are supported")
        return value.rstrip("/")


class ProjectView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    slug: str
    name: str
    repository_url: str
    default_branch: str
    enabled: bool
    created_at: datetime


class TaskCreate(BaseModel):
    project_slug: str = Field(pattern=r"^[a-z0-9][a-z0-9_-]{0,79}$")
    prompt: str = Field(min_length=5, max_length=20_000)
    task_type: Literal["coding"] = "coding"
    base_commit: str | None = Field(default=None, pattern=r"^[0-9a-fA-F]{7,40}$")


class TaskView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    project_slug: str
    task_type: str
    prompt: str
    base_commit: str | None
    status: str
    workflow_id: str
    result: dict[str, Any] | None
    error: dict[str, Any] | None
    created_at: datetime
    updated_at: datetime


class ChatSessionCreate(BaseModel):
    title: str = Field(default="Session", min_length=1, max_length=200)
    project_slug: str = Field(default="", pattern=r"^(|[a-z0-9][a-z0-9_-]{0,79})$")

    @field_validator("title")
    @classmethod
    def strip_title(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Session title cannot be blank.")
        return value


class ChatSessionUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    archived: bool | None = None

    @field_validator("title")
    @classmethod
    def strip_title(cls, value: str | None) -> str | None:
        if value is None:
            return value
        value = value.strip()
        if not value:
            raise ValueError("Session title cannot be blank.")
        return value


class ChatSessionView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    title: str
    project_slug: str
    archived: bool
    created_at: datetime
    updated_at: datetime


class ChatMessageCreate(BaseModel):
    role: Literal["user", "assistant", "system"]
    content: str = Field(min_length=1, max_length=40_000)
    run_id: str | None = Field(default=None, max_length=128)


class ChatMessageView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    session_id: UUID
    role: str
    content: str
    run_id: str | None
    created_at: datetime


class TaskEventCreate(BaseModel):
    event_type: str = Field(pattern=r"^[a-z][a-z0-9_.-]{1,63}$")
    payload: dict[str, Any] = Field(default_factory=dict)


class TaskEventView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    event_type: str
    payload: dict[str, Any]
    created_at: datetime


class ProjectMemoryCreate(BaseModel):
    memory_type: Literal["fact", "decision", "preference", "architecture", "note"] = "note"
    title: str = Field(min_length=1, max_length=200)
    content: str = Field(min_length=1, max_length=20_000)
    tags: list[str] = Field(default_factory=list, max_length=20)
    source: str | None = Field(default=None, max_length=200)
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)

    @field_validator("title", "content")
    @classmethod
    def strip_required_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("This field cannot be blank.")
        return value

    @field_validator("tags")
    @classmethod
    def normalize_tags(cls, values: list[str]) -> list[str]:
        normalized = list(dict.fromkeys(tag.strip().lower() for tag in values if tag.strip()))
        if any(len(tag) > 40 for tag in normalized):
            raise ValueError("Memory tags must be 40 characters or fewer.")
        return normalized


class ProjectMemoryView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    project_id: UUID
    memory_type: str
    title: str
    content: str
    tags: list[str]
    source: str | None
    confidence: float
    created_at: datetime
    updated_at: datetime


class PlanItemInput(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=4000)
    priority: Literal["critical", "high", "medium", "low"] = "medium"
    acceptance_criteria: list[str] = Field(default_factory=list, max_length=20)
    execution_prompt: str = Field(default="", max_length=8000)

    @field_validator("title")
    @classmethod
    def clean_plan_title(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Task title cannot be blank.")
        return value


class ProjectPlanCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    summary: str = Field(default="", max_length=10000)
    research_summary: str = Field(default="", max_length=20000)
    references: list[dict[str, Any]] = Field(default_factory=list, max_length=50)
    items: list[PlanItemInput] = Field(min_length=1, max_length=50)

    @field_validator("title")
    @classmethod
    def clean_plan_title(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Plan title cannot be blank.")
        return value


class PlanItemStatusUpdate(BaseModel):
    status: Literal["todo", "in_progress", "done", "blocked"]
