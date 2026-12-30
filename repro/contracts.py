"""正式实验与未来适配草稿的边界。"""
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol


@dataclass(frozen=True)
class AuthorRequest:
    paper: dict
    checkout: Path
    claim: dict
    interfaces: tuple[str, ...]


@dataclass(frozen=True)
class AdapterDraft:
    files: dict[str, str]
    evidence: tuple[str, ...]
    tests: tuple[str, ...]
    review_notes: tuple[str, ...]


class AdapterAuthor(Protocol):
    def propose(self, request: AuthorRequest) -> AdapterDraft:
        """只返回草稿。调用方负责隔离验证与人工审核。"""
        ...


@dataclass(frozen=True)
class Task:
    key: str
    public: dict


class ModelAdapter(Protocol):
    def request(self, **inputs) -> dict: ...

    def close(self) -> None: ...


class MethodAdapter(Protocol):
    def predict(self, task: Task, arm: str, models: dict[str, ModelAdapter]) -> dict: ...


class BenchmarkAdapter(Protocol):
    metric: str
    labels: str
    excluded: list[str]

    def tasks(self) -> list[Task]: ...

    def score(self, task: Task, prediction: dict) -> dict: ...


class BatchMethod(Protocol):
    def prepare(self, stages, tasks: list[Task]) -> dict: ...

    def generate(self, stages, tasks: list[Task], name: str, context: dict) -> list[dict]: ...


class BatchBenchmark(Protocol):
    metric: str
    labels: str
    excluded: list[str]

    def tasks(self) -> list[Task]: ...

    def controls(self, root: Path, tasks: list[Task]) -> dict: ...

    def score_many(self, root: Path, predictions: list[dict]) -> tuple[list[dict], int]: ...
