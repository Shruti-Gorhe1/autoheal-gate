"""The agent pipeline.

Two engines produce the same ``AgentContext`` shape:

  * ``deterministic`` - pure log analysis. Always available, no cost.
  * ``llm``           - Google ADK agents over a local Ollama model, used to
                        widen coverage beyond what rules can reach.

The LLM engine never replaces the deterministic result wholesale. Its output
is cross-checked, and anything it produces that the rules can disprove is
discarded. That keeps a hallucinating model from becoming a release risk.
"""

from __future__ import annotations

import logging
import os
import fnmatch
from typing import Any

from app.agents import analyzers
from app.agents.base import Agent, AgentContext
from app.config import settings
from app.observability.telemetry import agent_span
from app.rag.rag_service import rag

logger = logging.getLogger("autoheal.agents")


# ===========================================================================
# 1. Triage
# ===========================================================================


class TriageAgent(Agent):
    name = "triage"

    def run(self, ctx: AgentContext) -> None:
        with agent_span("triage", **{"run.id": ctx.run_id}):
            if ctx.ci_passed:
                ctx.triage = {
                    "category": "none",
                    "confidence": 1.0,
                    "signal": None,
                    "failed_tests": [],
                    "note": "CI succeeded; no triage required.",
                }
                return
            ctx.triage = analyzers.classify(ctx.logs)

    def summary(self, ctx: AgentContext) -> str:
        category = ctx.triage.get("category", "unknown")
        tests = len(ctx.triage.get("failed_tests") or [])
        if category == "none":
            return "CI passed; nothing to triage."
        return f"Classified as {category} ({tests} failing test(s))."


# ===========================================================================
# 2. Knowledge retrieval
# ===========================================================================


class RetrievalAgent(Agent):
    name = "retrieval"

    def run(self, ctx: AgentContext) -> None:
        if ctx.ci_passed:
            ctx.knowledge = {"results": [], "context": "", "skipped": True}
            return

        query = " ".join(
            filter(
                None,
                [
                    ctx.triage.get("category", ""),
                    ctx.triage.get("signal") or "",
                    ctx.logs[-2000:],
                ],
            )
        )
        with agent_span("retrieval", **{"run.id": ctx.run_id}) as span:
            results = rag.retrieve(query, top_k=settings.rag_top_k)
            span.set_attribute("rag.result_count", str(len(results)))

        ctx.knowledge = {
            "results": results,
            "context": rag.format_context(results),
            "mode": rag.stats().get("retrieval_mode"),
        }

    def summary(self, ctx: AgentContext) -> str:
        if ctx.knowledge.get("skipped"):
            return "Skipped; CI passed."
        return f"Retrieved {len(ctx.knowledge.get('results', []))} knowledge chunk(s)."


# ===========================================================================
# 3. Root cause
# ===========================================================================


class RootCauseAgent(Agent):
    name = "root_cause"

    def __init__(self, llm_engine: Any = None):
        self.llm_engine = llm_engine

    def run(self, ctx: AgentContext) -> None:
        if ctx.ci_passed:
            ctx.root_cause = {
                "summary": "CI passed. No root cause to determine.",
                "confidence": 1.0,
                "evidence": [],
                "likely_files": [],
                "method": "short-circuit",
            }
            return

        with agent_span("root_cause", **{"run.id": ctx.run_id}):
            baseline = analyzers.analyze_root_cause(
                ctx.logs, ctx.diff, ctx.triage, ctx.repo_path
            )
            source_evidence = ctx.metadata.get("source_evidence", {})
            cicd_evidence = ctx.metadata.get("cicd_evidence", {})
            baseline["remote_evidence"] = {
                "source_provider": source_evidence.get("provider"),
                "diff_source": source_evidence.get("diff_source"),
                "cicd_provider": cicd_evidence.get("provider"),
                "log_source": cicd_evidence.get("log_source"),
                "source_file_available": bool(ctx.repo_path) or bool(
                    source_evidence.get("capabilities", {}).get("get_file")
                ),
            }

            if self.llm_engine is None:
                ctx.root_cause = baseline
                return

            enriched = self.llm_engine.root_cause(ctx, baseline)
            ctx.root_cause = _reconcile_root_cause(baseline, enriched)

    def summary(self, ctx: AgentContext) -> str:
        return f"{ctx.root_cause.get('summary', '')[:160]}"


def _reconcile_root_cause(
    baseline: dict[str, Any], enriched: dict[str, Any] | None
) -> dict[str, Any]:
    """Keep the model's prose only when it agrees with the observed facts.

    The deterministic file list and confidence ceiling always win, because
    those are derived from the logs rather than generated.
    """
    if not isinstance(enriched, dict) or not enriched.get("summary"):
        return baseline

    merged = dict(baseline)
    merged["summary"] = str(enriched["summary"])[:2000]
    merged["method"] = "llm+deterministic"

    # A model may not raise confidence above what the evidence supports.
    try:
        model_confidence = float(enriched.get("confidence", 0))
    except (TypeError, ValueError):
        model_confidence = 0.0
    merged["confidence"] = round(min(model_confidence, baseline.get("confidence", 0.0)), 2)

    # Extra files are hypotheses, never authority. Only repository-shaped
    # paths are kept, test paths stay excluded, and absolute/secret-adjacent
    # paths never enter the fix context.
    from app.gate.policy import is_test_path, normalize_path

    def safe_hypothesis(value: str) -> str | None:
        path = normalize_path(value)
        if (
            not path
            or path.startswith("../")
            or path.startswith("/")
            or "\\" in value
            or is_test_path(path)
        ):
            return None
        return path

    extra = [
        safe
        for f in (enriched.get("likely_files") or [])
        if isinstance(f, str)
        for safe in [safe_hypothesis(f)]
        if safe is not None and safe not in baseline.get("likely_files", [])
    ]
    merged["likely_files"] = list(baseline.get("likely_files", [])) + extra[:3]
    merged["llm_raw"] = enriched
    return merged


# ===========================================================================
# 4. Fix
# ===========================================================================


class FixAgent(Agent):
    name = "fix"

    def __init__(self, llm_engine: Any = None):
        self.llm_engine = llm_engine

    def run(self, ctx: AgentContext) -> None:
        if ctx.ci_passed:
            ctx.fix = {"patch": "", "proposal": "No fix required.", "confidence": 1.0}
            return

        with agent_span("fix", **{"run.id": ctx.run_id}):
            candidate = analyzers.synthesize_fix(ctx.logs, ctx.root_cause, ctx.repo_path)

            if candidate.get("patch"):
                ctx.fix = candidate
                return

            if self.llm_engine is None:
                ctx.fix = candidate
                return

            # The model can only respond to code it has actually been shown.
            # Without this, "fix the retriever" is a description of the bug
            # class, not an edit to a specific line. When there's no local
            # checkout -- the common case for a repository only reached via
            # webhook -- fall back to reading the file remotely, through the
            # resolved provider when one is set, or directly from GitHub
            # otherwise (kept for callers that only ever set github_token).
            remote_reader = None
            if ctx.provider is not None:
                provider = ctx.provider

                def remote_reader(path: str) -> str | None:
                    return provider.get_file_sync(ctx.repository, ctx.commit_sha, path)

            elif ctx.github_token:
                from app.services.github_client import fetch_file_sync

                def remote_reader(path: str) -> str | None:
                    return fetch_file_sync(
                        ctx.github_token, ctx.repository, path, ctx.commit_sha
                    )

            file_contents = analyzers.gather_fix_context(
                ctx.repo_path,
                ctx.root_cause.get("likely_files", []),
                max_files=int(ctx.policy.get("max_changed_files", 3)),
                remote_reader=remote_reader,
            )

            proposed = self.llm_engine.propose_fix(ctx, file_contents)
            if not isinstance(proposed, dict) or not proposed.get("patch"):
                # The model may still explain, in prose, why no safe edit was
                # possible even with the file in hand -- surface that over
                # the generic deterministic message when it says more.
                if isinstance(proposed, dict) and proposed.get("proposal"):
                    ctx.fix = {
                        **candidate,
                        "proposal": str(proposed["proposal"])[:2000],
                        "method": "llm-declined",
                    }
                else:
                    ctx.fix = candidate
                return

            patch = str(proposed.get("patch", ""))
            from app.gate.policy import (
                changed_files_in_patch,
                changed_line_count,
                is_test_path,
                is_valid_unified_diff,
                normalize_path,
                patch_contains_secret,
            )

            if not is_valid_unified_diff(patch):
                ctx.fix = {
                    **candidate,
                    "proposal": "The model produced an invalid unified diff.",
                    "method": "llm-rejected",
                }
                return

            changed_files = changed_files_in_patch(patch)
            protected = ctx.policy.get("protected_paths", [])
            if patch_contains_secret(patch):
                ctx.fix = {
                    **candidate,
                    "proposal": "The model proposed a patch containing secret-like content.",
                    "method": "llm-rejected",
                }
                return
            if any(
                fnmatch.fnmatch(normalize_path(path), pattern)
                or (
                    pattern.endswith("/**")
                    and normalize_path(path).startswith(pattern[:-3] + "/")
                )
                for path in changed_files
                for pattern in protected
            ):
                ctx.fix = {
                    **candidate,
                    "proposal": "The model proposed modifying a protected path.",
                    "method": "llm-rejected",
                }
                return
            if any(is_test_path(path) for path in changed_files) and ctx.policy.get(
                "forbid_test_modification", True
            ):
                ctx.fix = {
                    **candidate,
                    "proposal": "The model proposed modifying test files.",
                    "method": "llm-rejected",
                }
                return
            if len(changed_files) > int(ctx.policy.get("max_changed_files", 3)):
                ctx.fix = {
                    **candidate,
                    "proposal": "The model proposed too many changed files.",
                    "method": "llm-rejected",
                }
                return
            if changed_line_count(patch) > int(ctx.policy.get("max_changed_lines", 60)):
                ctx.fix = {
                    **candidate,
                    "proposal": "The model proposed too many changed lines.",
                    "method": "llm-rejected",
                }
                return

            ctx.fix = {
                "patch": patch,
                "proposal": str(proposed.get("proposal", ""))[:2000],
                "validation_plan": str(proposed.get("validation_plan", ""))[:1000],
                "confidence": 0.6,
                "method": "llm-proposal",
                "files_provided": list(file_contents.keys()),
            }

    def summary(self, ctx: AgentContext) -> str:
        if not ctx.fix.get("patch"):
            return "No candidate fix was produced."
        from app.gate.policy import changed_files_in_patch

        files = changed_files_in_patch(ctx.fix["patch"])
        return f"Proposed a fix touching {', '.join(files) or 'unknown files'}."


# ===========================================================================
# 5. Change impact
# ===========================================================================


class ChangeImpactAgent(Agent):
    """Assess blast radius before a candidate patch is validated."""

    name = "change_impact"

    def run(self, ctx: AgentContext) -> None:
        if ctx.ci_passed:
            ctx.change_impact = {
                "changed_files": [],
                "changed_lines": 0,
                "risk": "none",
                "summary": "No change was proposed because CI passed.",
            }
            return

        from app.gate.policy import (
            changed_files_in_patch,
            changed_line_count,
            is_test_path,
            _matches_any,
        )

        patch = ctx.fix.get("patch", "")
        files = changed_files_in_patch(patch)
        lines = changed_line_count(patch)
        protected = [
            path
            for path in files
            if _matches_any(path, ctx.policy.get("protected_paths", []))
        ]
        tests = [path for path in files if is_test_path(path)]

        risk = "low"
        if protected:
            risk = "critical"
        elif len(files) > 1 or lines > 30:
            risk = "high"
        elif tests:
            risk = "high"
        elif len(files) == 1:
            risk = "medium"

        ctx.change_impact = {
            "changed_files": files,
            "changed_lines": lines,
            "protected_files": protected,
            "test_files": tests,
            "risk": risk,
            "summary": (
                f"{risk} impact: {len(files)} file(s), {lines} changed line(s)."
            ),
        }

    def summary(self, ctx: AgentContext) -> str:
        return str(ctx.change_impact.get("summary", "Impact assessed."))


# ===========================================================================
# 6. Patch review
# ===========================================================================


class PatchReviewAgent(Agent):
    """Perform deterministic pre-validation review of a candidate patch."""

    name = "patch_review"

    def run(self, ctx: AgentContext) -> None:
        if ctx.ci_passed:
            ctx.patch_review = {
                "approved": True,
                "reviewed": False,
                "issues": [],
                "summary": "No patch required.",
            }
            return

        from app.gate.policy import (
            changed_files_in_patch,
            changed_line_count,
            is_test_path,
            is_valid_unified_diff,
            patch_contains_secret,
            _matches_any,
        )

        patch = ctx.fix.get("patch", "")
        issues: list[str] = []
        if not patch:
            ctx.patch_review = {
                "approved": False,
                "reviewed": True,
                "issues": ["No candidate patch is available."],
                "summary": "Patch review rejected the run: no patch exists.",
            }
            return
        if not is_valid_unified_diff(patch):
            issues.append("Patch is not a valid unified diff.")

        files = changed_files_in_patch(patch)
        if patch_contains_secret(patch):
            issues.append("Patch contains secret-like content.")
        if ctx.policy.get("forbid_test_modification", True) and any(
            is_test_path(path) for path in files
        ):
            issues.append("Patch modifies a test file.")
        if any(
            _matches_any(path, ctx.policy.get("protected_paths", []))
            for path in files
        ):
            issues.append("Patch modifies a protected path.")
        if len(files) > int(ctx.policy.get("max_changed_files", 3)):
            issues.append("Patch exceeds the maximum changed-file count.")
        if changed_line_count(patch) > int(ctx.policy.get("max_changed_lines", 60)):
            issues.append("Patch exceeds the maximum changed-line count.")

        if issues:
            ctx.patch_review = {
                "approved": False,
                "reviewed": True,
                "issues": issues,
                "summary": "Patch review rejected the candidate patch.",
            }
            ctx.fix["patch"] = ""
            ctx.fix["proposal"] = "The patch was rejected by deterministic patch review."
            ctx.fix["method"] = "patch-review-rejected"
        else:
            ctx.patch_review = {
                "approved": True,
                "reviewed": True,
                "issues": [],
                "summary": "Patch review approved the candidate patch for isolated validation.",
            }

    def summary(self, ctx: AgentContext) -> str:
        return str(ctx.patch_review.get("summary", "Patch reviewed."))


# ===========================================================================
# 7. Validation
# ===========================================================================


class ValidationAgent(Agent):
    """Apply the candidate fix to a disposable copy and run the tests.

    The source repository is never modified. If validation cannot run, that is
    reported honestly rather than assumed to pass; the policy engine treats an
    unproven fix as unfit for release.

    A local checkout is used when one is registered. Otherwise, given a
    GitHub token, the exact commit under evaluation is downloaded as a
    disposable snapshot and validated the same way -- this is what lets a
    repository reached only through a webhook still reach a genuinely proven
    verdict, rather than an indefinite HOLD with no way to ever resolve it.
    """

    name = "validation"

    def run(self, ctx: AgentContext) -> None:
        if ctx.ci_passed:
            ctx.validation = {
                "attempted": False,
                "patch_applied": False,
                "tests_passed": True,
                "reason": "CI passed; validation was unnecessary.",
            }
            return

        patch = ctx.fix.get("patch", "")
        if not patch.strip():
            ctx.validation = {
                "attempted": False,
                "patch_applied": False,
                "tests_passed": False,
                "reason": "There was no candidate fix to validate.",
            }
            return

        from app.services.remediation import validate_patch, validate_patch_from_snapshot

        with agent_span("validation", **{"run.id": ctx.run_id}):
            if ctx.repo_path and os.path.isdir(ctx.repo_path):
                ctx.validation = validate_patch(
                    repo_path=ctx.repo_path,
                    patch=patch,
                    test_command=ctx.test_command,
                    setup_command=ctx.setup_command,
                    job_id=ctx.run_id,
                )
            else:
                ctx.validation = validate_patch_from_snapshot(
                    github_token=ctx.github_token,
                    repository=ctx.repository,
                    commit_sha=ctx.commit_sha,
                    patch=patch,
                    test_command=ctx.test_command,
                    setup_command=ctx.setup_command,
                    provider=ctx.provider,
                    job_id=ctx.run_id,
                )

    def summary(self, ctx: AgentContext) -> str:
        if not ctx.validation.get("attempted"):
            return str(ctx.validation.get("reason", "Validation did not run."))
        if ctx.validation.get("tests_passed"):
            return "The patched workspace passed its test suite."
        return "The patched workspace still fails its test suite."


# ===========================================================================
# Orchestration
# ===========================================================================


def _select_engine() -> tuple[Any, str]:
    """Resolve AGENT_ENGINE into a concrete engine instance."""
    choice = (settings.agent_engine or "auto").lower()

    if choice == "deterministic":
        return None, "deterministic"

    try:
        from app.agents.llm_engine import LLMEngine

        engine = LLMEngine()
        if engine.available():
            return engine, "llm"
        if choice == "adk":
            logger.warning(
                "AGENT_ENGINE=adk but the model backend is unreachable. "
                "Falling back to the deterministic engine."
            )
    except Exception as exc:
        if choice == "adk":
            logger.warning("LLM engine unavailable (%s); using deterministic rules.", exc)

    return None, "deterministic"


def run_pipeline(ctx: AgentContext) -> AgentContext:
    """Run all agents in order and return the populated context."""
    engine, engine_name = _select_engine()
    ctx.engine = engine_name

    agents: list[Agent] = [
        TriageAgent(),
        RetrievalAgent(),
        RootCauseAgent(engine),
        FixAgent(engine),
        ChangeImpactAgent(),
        PatchReviewAgent(),
        ValidationAgent(),
    ]

    with agent_span(
        "gate-pipeline",
        **{"run.id": ctx.run_id, "repository": ctx.repository, "engine": engine_name},
    ):
        for agent in agents:
            agent.execute(ctx)

    nodes: list[dict[str, Any]] = [
        {"id": "ci", "type": "ci_result", "ci_passed": ctx.ci_passed},
        {"id": "triage", "type": "triage", "data": ctx.triage},
        {"id": "retrieval", "type": "knowledge", "data": ctx.knowledge},
        {"id": "root_cause", "type": "hypothesis", "data": ctx.root_cause},
        {"id": "fix", "type": "patch", "data": ctx.fix},
        {"id": "change_impact", "type": "impact", "data": ctx.change_impact},
        {"id": "patch_review", "type": "review", "data": ctx.patch_review},
        {"id": "validation", "type": "validation", "data": ctx.validation},
    ]
    edges: list[dict[str, Any]] = [
        {"source": "ci", "target": "triage", "type": "classified_by", "authority": "direct"},
        {"source": "triage", "target": "retrieval", "type": "retrieval_query", "authority": "supporting"},
        {"source": "triage", "target": "root_cause", "type": "supports", "authority": "direct"},
        {"source": "retrieval", "target": "root_cause", "type": "provides_context", "authority": "supporting"},
        {"source": "root_cause", "target": "fix", "type": "generated_from", "authority": "direct"},
        {"source": "fix", "target": "change_impact", "type": "assessed_by", "authority": "direct"},
        {"source": "change_impact", "target": "patch_review", "type": "reviewed_by", "authority": "direct"},
        {"source": "patch_review", "target": "validation", "type": "validated_by", "authority": "direct"},
    ]
    ctx.evidence_graph = {
        "run_id": ctx.run_id,
        "nodes": nodes,
        "edges": edges,
    }

    return ctx
