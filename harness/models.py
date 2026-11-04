from dataclasses import dataclass, field, asdict
from enum import Enum
from typing import List, Optional, Dict, Any


class EvalStatus(str, Enum):
    PASS = "PASS"
    FAIL = "FAIL"
    TIMEOUT = "TIMEOUT"
    TAMPER_DETECTED = "TAMPER_DETECTED"
    SYNTAX_ERROR = "SYNTAX_ERROR"
    PATCH_ERROR = "PATCH_ERROR"
    INFRA_ERROR = "INFRA_ERROR"


@dataclass
class ResourceLimits:
    timeout_sec: int = 15
    memory_mb: int = 256
    cpu_quota: float = 1.0


@dataclass
class TaskSpec:
    task_id: str
    description: str
    test_command: str = "python3 -m unittest discover -s tests -p 'test_*.py'"
    protected_paths: List[str] = field(default_factory=lambda: ["tests/"])
    limits: ResourceLimits = field(default_factory=ResourceLimits)


@dataclass
class GateResults:
    patch_applied: bool = False
    anti_tamper_passed: bool = False
    ast_syntax_passed: bool = False
    tests_passed: bool = False


@dataclass
class EvaluationArtifact:
    task_id: str
    status: EvalStatus
    sandbox_mode: str
    duration_ms: int
    exit_code: int
    gates: GateResults
    modified_files: List[str] = field(default_factory=list)
    stdout: str = ""
    stderr: str = ""
    error_detail: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        data = asdict(self)
        data["status"] = self.status.value
        return data
