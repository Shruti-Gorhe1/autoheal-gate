"""Security guards shared by execution, audit, and observability paths."""
from __future__ import annotations

import re
import shlex
from pathlib import Path
from typing import Any

_SECRET_KEY_RE = re.compile(
    r"(?i)(api[_-]?key|access[_-]?token|refresh[_-]?token|client[_-]?secret|secret|password|authorization|webhook[_-]?secret)"
)
_BEARER_RE = re.compile(r"(?i)\b(bearer|basic)\s+[A-Za-z0-9+/=_\-.]+")
_GITHUB_TOKEN_RE = re.compile(r"\b(?:gh[ps]_[A-Za-z0-9_]+|github_pat_[A-Za-z0-9_]+)\b")
_AWS_KEY_RE = re.compile(r"\bAKIA[0-9A-Z]{16}\b")
_JWT_RE = re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b")
_PRIVATE_KEY_RE = re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----.*?-----END (?:RSA |EC |OPENSSH )?PRIVATE KEY-----", re.DOTALL)
_DATABASE_URL_RE = re.compile(r"(?i)\b(?:postgres(?:ql)?|mysql|mssql|mongodb(?:\+srv)?|redis)://[^\s]+")

# Commands that can turn the validation workspace into a network/control-plane
# escape hatch. Normal test commands such as python/pytest/git/echo remain
# supported. This is deliberately conservative rather than pretending that
# shell execution is a security boundary.
_DANGEROUS_COMMANDS = re.compile(
    r"(?i)(?:^|[;&|]\s*)"
    r"(?:curl|wget|certutil|bitsadmin|invoke-webrequest|iwr|irm|start-bitstransfer)\b"
    r"|\b(?:git\s+push|git\s+remote\s+set-url|gh\s+(?:auth|repo|pr))\b"
    r"|\b(?:powershell|pwsh)\s+.*(?:download|invoke-webrequest|start-bitstransfer)\b"
    r"|\b(?:rm\s+-rf|rmdir\s+/s|del\s+/f\s+/s)\b"
    r"|\b(?:nc|ncat|netcat)\b"
)

_ALLOWED_EXECUTABLES = {
    "python",
    "python.exe",
    "py",
    "pytest",
    "pytest.exe",
    "pip",
    "pip.exe",
    "npm",
    "npm.cmd",
    "node",
    "node.exe",
    "git",
    "git.exe",
    "echo",
    "exit",
}


def redact_secrets(value: Any) -> Any:
    """Recursively redact values likely to contain credentials."""
    if isinstance(value, dict):
        return {
            str(k): "[REDACTED]" if _SECRET_KEY_RE.search(str(k)) else redact_secrets(v)
            for k, v in value.items()
        }
    if isinstance(value, list):
        return [redact_secrets(v) for v in value]
    if isinstance(value, tuple):
        return tuple(redact_secrets(v) for v in value)
    if isinstance(value, str):
        value = _BEARER_RE.sub("[REDACTED]", value)
        value = _GITHUB_TOKEN_RE.sub("[REDACTED]", value)
        value = _AWS_KEY_RE.sub("[REDACTED]", value)
        value = _JWT_RE.sub("[REDACTED]", value)
        value = _PRIVATE_KEY_RE.sub("[REDACTED]", value)
        value = _DATABASE_URL_RE.sub("[REDACTED]", value)
        return value
    return value


def safe_error(value: Any, limit: int = 1000) -> str:
    text = str(redact_secrets(value))
    return text[:limit]


def validate_execution_command(command: str | None) -> tuple[bool, str | None]:
    """Allow only known validation executables and reject shell/control-plane syntax."""
    if not command or not command.strip():
        return True, None
    if _DANGEROUS_COMMANDS.search(command):
        return False, "The execution command contains a blocked network, credential, or destructive operation."
    if any(token in command for token in ("`", "$(", "&&", "||", ";")):
        return False, "Shell command chaining and substitution are not allowed."
    try:
        parts = shlex.split(command, posix=False)
    except ValueError:
        return False, "The execution command could not be parsed safely."
    if not parts:
        return True, None
    executable = Path(parts[0].strip('"')).name.lower()
    if executable not in _ALLOWED_EXECUTABLES:
        return False, f"Execution of '{executable}' is not allowed."
    return True, None
