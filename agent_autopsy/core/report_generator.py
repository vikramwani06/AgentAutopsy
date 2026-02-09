"""Report generator — produces layered markdown autopsy reports.

Reports are rendered from versioned Jinja2 templates stored in
``agent_autopsy/core/templates/``. Separate templates exist for
passed and failed traces so they can be extended, updated, versioned,
and maintained independently.

Template files:
  - ``report_passed.md.j2``  — for traces that passed all checks
  - ``report_failed.md.j2``  — for traces where issues were detected

This module is responsible for:
  1. Extracting structured data from the trace and result objects.
  2. Building a context dict that the template can consume.
  3. Rendering the template and returning an ``AutopsyReport``.
"""

import json
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, select_autoescape

from agent_autopsy.core.models import (
    AutopsyReport,
    AutopsyResult,
    AutopsyStatus,
    CanonicalTrace,
    DetectedFailure,
    FailureEvidence,
    Severity,
)


# ---------------------------------------------------------------------------
# Template engine setup
# ---------------------------------------------------------------------------

_TEMPLATE_DIR = Path(__file__).parent / "templates"

_jinja_env = Environment(
    loader=FileSystemLoader(str(_TEMPLATE_DIR)),
    autoescape=select_autoescape(disabled_extensions=("md.j2",)),
    trim_blocks=True,
    lstrip_blocks=True,
    keep_trailing_newline=True,
)


# ---------------------------------------------------------------------------
# Labels & mappings
# ---------------------------------------------------------------------------

_SEVERITY_LABELS = {
    Severity.CRITICAL: "Critical",
    Severity.HIGH: "High",
    Severity.MEDIUM: "Medium",
    Severity.LOW: "Low",
    Severity.INFO: "Informational",
}

_SEVERITY_IMPACT = {
    Severity.CRITICAL: "The workflow produced a fundamentally wrong or empty result. End-users would receive incorrect or no information.",
    Severity.HIGH: "The workflow completed but the output is unreliable. Key information is missing or wrong.",
    Severity.MEDIUM: "The workflow mostly succeeded but has quality gaps that could affect accuracy.",
    Severity.LOW: "A minor inconsistency was found that is unlikely to affect the end result.",
    Severity.INFO: "No issues detected.",
}

_FAILURE_TYPE_LABELS = {
    "state_drift": "Execution Deviated from the Plan",
    "silent_retry_masking": "Errors Were Silently Hidden by Retries",
    "false_terminal_success": "Reported Success but Produced No Output",
    "retry_without_learning": "Repeated the Same Failed Approach",
}


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def generate_report(result: AutopsyResult, trace: CanonicalTrace) -> AutopsyReport:
    """Generate a layered, multi-audience autopsy report from templates."""
    is_pass = result.status == AutopsyStatus.PASS

    if is_pass:
        rendered = _render_passed_report(result, trace)
    else:
        rendered = _render_failed_report(result, trace)

    return AutopsyReport(
        summary=rendered,
        primary_failure_explanation="",
        secondary_failure_explanations="",
        root_cause_analysis="",
        suggested_fixes="",
    )


# ---------------------------------------------------------------------------
# Passed report rendering
# ---------------------------------------------------------------------------


def _render_passed_report(result: AutopsyResult, trace: CanonicalTrace) -> str:
    """Build context and render the passed report template."""
    step_rows = _extract_workflow_steps(trace)
    plan_info = _extract_plan_info(trace)

    total_duration = ""
    if trace.start_time and trace.end_time:
        total_ms = (trace.end_time - trace.start_time).total_seconds() * 1000
        total_duration = _format_duration(total_ms)

    ctx = {
        "workflow_name": trace.name or "",
        "trace_id": result.trace_id,
        "severity_label": _SEVERITY_LABELS.get(result.overall_severity, "Unknown"),
        "confidence": result.confidence,
        "total_spans": result.total_spans_analyzed,
        "user_input": _extract_user_input(trace),
        "steps": [{"name": n, "duration": d, "status": s} for n, d, s in step_rows],
        "total_duration": total_duration,
        "plan": plan_info,
        "output_summary": _extract_output_summary(trace),
        "provider": trace.provider,
        "tags": trace.tags,
        "start_time": trace.start_time.isoformat() if trace.start_time else "",
        "end_time": trace.end_time.isoformat() if trace.end_time else "",
        "spans": [
            {
                "span_id": s.span_id[:12] + "…",
                "name": s.name,
                "span_type": s.span_type,
                "duration": _format_duration(s.duration_ms) if s.duration_ms else "—",
            }
            for s in trace.spans
        ],
        # Additional context for extended template
        "execution_context": {
            "trace_id": result.trace_id,
            "duration": total_duration,
            "environment": trace.provider,
            "agent": trace.name or "LangGraph",
        },
        "outcome_summary": {
            "status": "Passed",
            "signal": "All checkpoints satisfied",
            "deviation": "None detected",
        },
    }

    template = _jinja_env.get_template("report_passed.md.j2")
    return template.render(**ctx)


# ---------------------------------------------------------------------------
# Failed report rendering
# ---------------------------------------------------------------------------


def _render_failed_report(result: AutopsyResult, trace: CanonicalTrace) -> str:
    """Build context and render the failed report template."""
    total_failures = len(result.primary_failures) + len(result.secondary_failures)

    # Build consolidated issues
    issues = _build_issues_context(result.primary_failures)
    minor_issues = _build_issues_context(result.secondary_failures)

    # At-a-glance summary
    issues_at_glance = []
    for issue in issues:
        issues_at_glance.append({
            "number": issue["number"],
            "label": issue["friendly_type"],
            "severity": issue["severity_label"],
            "count_note": f" ({issue['occurrence_count']} occurrences)" if issue["occurrence_count"] > 1 else "",
        })

    # Root causes
    failure_types = {f.failure_type for f in result.primary_failures + result.secondary_failures}
    root_causes = _build_root_causes(failure_types)
    has_compound = len(failure_types) > 1

    # Recommended actions
    actions, observability_action = _build_actions(failure_types)

    # Extract additional context
    step_rows = _extract_workflow_steps(trace)
    plan_info = _extract_plan_info(trace)
    total_duration = ""
    if trace.start_time and trace.end_time:
        total_ms = (trace.end_time - trace.start_time).total_seconds() * 1000
        total_duration = _format_duration(total_ms)

    ctx = {
        "workflow_name": trace.name or "",
        "trace_id": result.trace_id,
        "severity_label": _SEVERITY_LABELS.get(result.overall_severity, "Unknown"),
        "confidence": result.confidence,
        "total_spans": result.total_spans_analyzed,
        "total_failures": total_failures,
        "business_impact": _SEVERITY_IMPACT.get(result.overall_severity, ""),
        "issues_at_glance": issues_at_glance,
        "issues": issues,
        "minor_issues": minor_issues,
        "root_causes": root_causes,
        "has_compound_failure": has_compound,
        "compound_failure_text": (
            "Multiple failure types were detected in the same workflow, indicating "
            "systemic gaps in error handling, state management, and output validation. "
            "These issues likely share a common architectural root: the workflow "
            "stages operate in isolation without cross-stage validation."
        ),
        "recommended_actions": actions,
        "observability_action": observability_action,
        # Additional context for extended template
        "total_duration": total_duration,
        "provider": trace.provider,
        "tags": trace.tags,
        "user_input": _extract_user_input(trace),
        "plan": plan_info,
        "steps": [{"name": n, "duration": d, "status": s} for n, d, s in step_rows],
    }

    template = _jinja_env.get_template("report_failed.md.j2")
    return template.render(**ctx)


def _extract_user_input(trace: CanonicalTrace) -> str:
    """Extract the user's original query from the trace input."""
    inp = trace.input
    if not inp:
        return ""
    if isinstance(inp, str):
        return inp
    if isinstance(inp, dict):
        for key in ("query", "question", "input", "prompt", "message", "text"):
            if key in inp and isinstance(inp[key], str) and inp[key].strip():
                return inp[key].strip()
        # If there's a nested messages list (chat format)
        messages = inp.get("messages", [])
        if messages and isinstance(messages[-1], dict):
            return messages[-1].get("content", "")
    return str(inp)[:200]


def _extract_workflow_steps(trace: CanonicalTrace) -> list[tuple[str, str, str]]:
    """Extract workflow steps as (name, duration_str, status) tuples.

    Only includes meaningful workflow-level steps, not internal sub-spans.
    """
    if not trace.spans:
        return []

    # Use top-level spans (children of root) for the step overview.
    # If there's a single root span, use its children instead.
    root_spans = trace.root_spans
    if len(root_spans) == 1:
        steps = trace.children_of(root_spans[0].span_id)
        if not steps:
            steps = root_spans
    else:
        steps = root_spans

    rows: list[tuple[str, str, str]] = []
    for s in steps:
        dur = _format_duration(s.duration_ms) if s.duration_ms else "—"
        status = "Error" if s.has_error else "Completed"
        rows.append((s.name, dur, status))

    return rows


def _extract_plan_info(trace: CanonicalTrace) -> dict[str, Any]:
    """Extract plan details from a planner span's output."""
    for s in trace.spans:
        if "planner" not in s.name.lower():
            continue
        output = s.output
        if not output:
            continue
        if isinstance(output, dict):
            # Look for plan in the output directly or nested under a key
            plan = output.get("plan", output)
            if isinstance(plan, dict):
                return plan
        if isinstance(output, str):
            try:
                parsed = json.loads(output)
                if isinstance(parsed, dict):
                    return parsed.get("plan", parsed)
            except (json.JSONDecodeError, TypeError):
                pass
    return {}


def _extract_output_summary(trace: CanonicalTrace) -> str:
    """Extract a readable output summary from the trace."""
    output = trace.output
    if not output:
        return ""

    if isinstance(output, str):
        return output[:500] if len(output) > 500 else output

    if isinstance(output, dict):
        # Look for content fields
        for key in ("summary", "result", "answer", "response", "output", "text"):
            val = output.get(key)
            if isinstance(val, str) and val.strip():
                text = val.strip()
                return text[:500] if len(text) > 500 else text

        # Look for research results
        results = output.get("results", output.get("research_results", []))
        if isinstance(results, list) and results:
            lines = []
            for r in results[:10]:
                lines.append(f"- {r}" if isinstance(r, str) else f"- {str(r)[:150]}")
            return "\n".join(lines)

    return ""


def _format_duration(ms: float | None) -> str:
    """Format milliseconds into a human-readable duration."""
    if ms is None:
        return "—"
    if ms < 1000:
        return f"{ms:.0f}ms"
    return f"{ms / 1000:.1f}s"


# ===================================================================
# Context builders for failed report template
# ===================================================================


def _build_issues_context(failures: list[DetectedFailure]) -> list[dict[str, Any]]:
    """Build consolidated issue dicts for the template, grouped by failure type."""
    if not failures:
        return []

    grouped: dict[str, list[DetectedFailure]] = {}
    for f in failures:
        grouped.setdefault(f.failure_type, []).append(f)

    issues: list[dict[str, Any]] = []
    issue_num = 0

    for failure_type, group in grouped.items():
        issue_num += 1
        best_severity = max(group, key=lambda f: _severity_rank(f.severity)).severity
        best_confidence = max(f.confidence for f in group)

        # Deduplicated evidence blocks (rendered markdown)
        evidence_blocks: list[str] = []
        seen_formatted: set[str] = set()
        for failure in group:
            for ev in failure.evidence:
                friendly = _format_evidence_friendly(failure_type, ev)
                if not friendly or friendly in seen_formatted:
                    continue
                seen_formatted.add(friendly)
                evidence_blocks.append(friendly)

        issues.append({
            "number": issue_num,
            "friendly_type": _FAILURE_TYPE_LABELS.get(failure_type, failure_type),
            "severity_label": _SEVERITY_LABELS.get(best_severity, "Unknown"),
            "confidence": best_confidence,
            "occurrence_count": len(group),
            "narrative": _get_narrative(failure_type),
            "evidence_blocks": evidence_blocks,
            "tech_ref": _build_technical_reference_group(group),
        })

    return issues


def _severity_rank(severity: Severity) -> int:
    """Return a numeric rank for sorting (higher = more severe)."""
    return {Severity.INFO: 0, Severity.LOW: 1, Severity.MEDIUM: 2,
            Severity.HIGH: 3, Severity.CRITICAL: 4}.get(severity, 0)


# ---------------------------------------------------------------------------
# Narrative text per failure type
# ---------------------------------------------------------------------------

_NARRATIVES = {
    "state_drift": (
        "The workflow started by creating a research plan that clearly defined "
        "what information to gather and which tools to use. However, the execution "
        "step ignored this plan and worked on completely unrelated topics. "
        "The final output does not address the original request."
    ),
    "false_terminal_success": (
        "The workflow ran through all of its steps — planning, research, and "
        "summarization — and reported a successful completion. However, the "
        "final output is empty. The system returned a blank answer while "
        "claiming everything worked. This is a silent failure: no error was "
        "raised, so monitoring dashboards would show this as a success."
    ),
    "silent_retry_masking": (
        "A step in the workflow failed on its first attempt. The system "
        "automatically retried it, and the retry appeared to succeed. However, "
        "the original failure was silently discarded — no log, no alert, no "
        "validation. Data gathered before the failure may have been lost, and "
        "the final result could be based on incomplete information."
    ),
    "retry_without_learning": (
        "A step in the workflow failed and was retried multiple times. Each "
        "retry used the exact same input and received the exact same error. "
        "The system did not adapt its approach between attempts, wasting "
        "resources and producing no useful result."
    ),
}


def _get_narrative(failure_type: str) -> str:
    return _NARRATIVES.get(failure_type, "")


# ---------------------------------------------------------------------------
# Evidence formatters (produce pre-rendered markdown strings)
# ---------------------------------------------------------------------------


def _format_evidence_friendly(failure_type: str, ev: FailureEvidence) -> str:
    details = ev.details or {}

    if failure_type == "state_drift":
        return _format_drift_evidence(ev, details)
    if failure_type == "false_terminal_success":
        return _format_empty_output_evidence(ev, details)
    if failure_type == "silent_retry_masking":
        return _format_retry_masking_evidence(ev, details)
    if failure_type == "retry_without_learning":
        return _format_retry_learning_evidence(ev, details)

    return f"> {ev.description}"


def _format_drift_evidence(ev: FailureEvidence, details: dict[str, Any]) -> str:
    lines: list[str] = []

    planned_tools = details.get("planned_tools", [])
    used_tools = details.get("used_tools", [])
    missing_tools = details.get("missing_tools", [])
    unexpected_tools = details.get("unexpected_tools", [])

    if planned_tools and used_tools:
        lines.append("| | Details |")
        lines.append("|---|---|")
        lines.append(f"| **Expected tools** | {', '.join(planned_tools)} |")
        lines.append(f"| **Actual tools used** | {', '.join(used_tools)} |")
        if missing_tools:
            lines.append(f"| **Missing (should have been used)** | {', '.join(missing_tools)} |")
        if unexpected_tools:
            lines.append(f"| **Unexpected (should not have been used)** | {', '.join(unexpected_tools)} |")
        lines.append("")
        lines.append(
            "**Impact:** The AI used tools that have nothing to do with the original "
            "request. None of the planned lookups were performed."
        )
        return "\n".join(lines)

    planned_facts = details.get("planned_facts", [])
    unaddressed_facts = details.get("unaddressed_facts", [])
    results_preview = details.get("results_preview", [])

    if planned_facts and unaddressed_facts:
        lines.append("**What the user asked for:**")
        for fact in planned_facts:
            marker = "[ ]" if fact in unaddressed_facts else "[x]"
            lines.append(f"- {marker} {fact}")
        lines.append("")
        if results_preview:
            lines.append("**What the AI actually researched instead:**")
            for r in results_preview:
                lines.append(f"- {r}")
            lines.append("")
        lines.append(
            f"**Impact:** {len(unaddressed_facts)} out of {len(planned_facts)} "
            f"requested items were never looked up. The user's question was not answered."
        )
        return "\n".join(lines)

    return f"> {ev.description}"


def _format_empty_output_evidence(ev: FailureEvidence, details: dict[str, Any]) -> str:
    empty_fields = details.get("empty_content_fields", [])
    validation_count = details.get("validation_spans_found")
    lines: list[str] = []

    if empty_fields:
        field_names = ", ".join(f"`{f}`" for f in empty_fields)
        lines.append("| | Details |")
        lines.append("|---|---|")
        lines.append(f"| **Empty output fields** | {field_names} |")
        lines.append(f"| **Workflow status** | Reported as \"completed\" |")
        lines.append(f"| **Quality check present** | {'Yes' if validation_count else 'No'} |")
        lines.append("")
        lines.append(
            "**What this means:** The workflow executed every step without errors, "
            "but the final output is blank. From a user's perspective, they asked "
            "a question and received an empty response. From a monitoring perspective, "
            "this looks like a successful execution — making it especially dangerous "
            "because it won't trigger any alerts."
        )

    if validation_count is not None and validation_count == 0:
        lines.append("")
        lines.append(
            "**Why it wasn't caught:** The workflow has no quality gate that checks "
            "whether the output actually contains meaningful content before marking "
            "the task as complete."
        )

    return "\n".join(lines) if lines else f"> {ev.description}"


def _format_retry_masking_evidence(ev: FailureEvidence, details: dict[str, Any]) -> str:
    total = details.get("total_attempts")
    failed = details.get("failed_attempts")
    lines: list[str] = []

    if total and failed:
        lines.append("| | Details |")
        lines.append("|---|---|")
        lines.append(f"| **Total attempts** | {total} |")
        lines.append(f"| **Failed attempts** | {failed} |")
        lines.append(f"| **Post-retry validation** | None |")
        lines.append("")
        lines.append(
            "**What this means:** The system encountered a failure, retried, and "
            "moved on as if nothing happened. Any data from the failed attempt was "
            "silently discarded. The final result may be incomplete or inconsistent, "
            "but there is no way to tell from the output alone."
        )
        return "\n".join(lines)

    return f"> {ev.description}"


def _format_retry_learning_evidence(ev: FailureEvidence, details: dict[str, Any]) -> str:
    total = details.get("total_attempts")
    identical = details.get("identical_consecutive_pairs")
    lines: list[str] = []

    if total and identical:
        lines.append("| | Details |")
        lines.append("|---|---|")
        lines.append(f"| **Total attempts** | {total} |")
        lines.append(f"| **Identical consecutive attempts** | {identical} |")
        lines.append(f"| **Strategy adjusted between retries** | No |")
        lines.append("")
        lines.append(
            "**What this means:** The system tried the same thing multiple times "
            "expecting a different result. Each attempt used identical input and "
            "received identical output. This wastes compute resources and delays "
            "the response without making any progress toward a solution."
        )
        return "\n".join(lines)

    return f"> {ev.description}"


# ---------------------------------------------------------------------------
# Technical reference builder (pre-rendered for template)
# ---------------------------------------------------------------------------


def _build_technical_reference_group(group: list[DetectedFailure]) -> str:
    """Build a single consolidated technical reference for a group of same-type failures."""
    first = group[0]
    lines = [
        "<details>",
        "<summary>Technical Reference (for developers)</summary>",
        "",
        "| Field | Value |",
        "|---|---|",
        f"| Detector | `{first.detector_name}` |",
        f"| Failure type | `{first.failure_type}` |",
    ]

    severities = sorted({f.severity.value for f in group})
    lines.append(f"| Severity | {', '.join(f'`{s}`' for s in severities)} |")

    confidences = sorted({f.confidence for f in group})
    lines.append(f"| Confidence | {', '.join(str(c) for c in confidences)} |")

    if len(group) > 1:
        lines.append(f"| Occurrences | {len(group)} |")

    all_span_ids: list[str] = []
    for f in group:
        for ev in f.evidence:
            all_span_ids.extend(ev.span_ids)
    if all_span_ids:
        unique_ids = list(dict.fromkeys(all_span_ids))
        formatted = ", ".join(f"`{s}`" for s in unique_ids)
        lines.append(f"| Span IDs | {formatted} |")

    lines.append("")

    seen_details: set[str] = set()
    ev_num = 0
    for f in group:
        for ev in f.evidence:
            if not ev.details:
                continue
            detail_key = json.dumps(ev.details, sort_keys=True, default=str)
            if detail_key in seen_details:
                continue
            seen_details.add(detail_key)
            ev_num += 1
            lines.append(f"**Evidence {ev_num}:**")
            lines.append("```json")
            lines.append(json.dumps(ev.details, indent=2, default=str))
            lines.append("```")
            lines.append("")

    lines.append("</details>")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Root cause & action builders (produce data for template)
# ---------------------------------------------------------------------------

_ROOT_CAUSES = {
    "state_drift": {
        "title": "Plan-Execution Disconnect",
        "description": (
            "The planner and executor stages of the workflow are not coupled. "
            "The planner produces a structured plan (objective, required facts, "
            "tools to use), but the executor does not reference or validate against "
            "this plan. There is no contract enforcement between these stages.\n\n"
            "In a well-designed multi-agent workflow, the executor should receive "
            "the plan as a binding input and validate each action against it. "
            "Currently, the executor operates independently, which allows it to "
            "drift to unrelated tasks without detection."
        ),
    },
    "silent_retry_masking": {
        "title": "Missing Post-Retry Validation",
        "description": (
            "The retry mechanism recovers from failures but does not validate "
            "the recovered state. When a step fails and is retried, any partial "
            "results from the failed attempt are silently discarded. The retry "
            "succeeds on its own terms but may produce output that is inconsistent "
            "with what was accumulated before the failure.\n\n"
            "This is a common pattern in agent systems where retry logic is "
            "implemented at the infrastructure level without domain-aware validation."
        ),
    },
    "false_terminal_success": {
        "title": "No Output Validation Gate",
        "description": (
            "The workflow lacks a final validation step that checks whether the "
            "output contains meaningful content. The summarizer step can return "
            "an empty string without raising an error, and the workflow accepts "
            "this as a successful completion.\n\n"
            "This creates a class of silent failures that are invisible to "
            "monitoring systems — the trace shows no errors, all steps completed, "
            "but the user receives no useful output."
        ),
    },
    "retry_without_learning": {
        "title": "Non-Adaptive Retry Strategy",
        "description": (
            "The retry mechanism re-executes failed steps with identical inputs. "
            "Without incorporating error context or adjusting the approach, "
            "subsequent attempts are guaranteed to produce the same failure. "
            "This indicates a naive retry implementation that does not distinguish "
            "between transient and deterministic failures."
        ),
    },
}

_ACTIONS = {
    "state_drift": {
        "title": "Enforce plan compliance during execution",
        "owner": "Development team",
        "description": (
            "Add a validation step between the planner and executor that compares "
            "the executor's actions against the plan. Specifically:"
        ),
        "action_items": [
            "After the researcher step, compare the tools actually used against `plan.tools_to_use`.",
            "Compare the topics researched against `plan.required_facts`.",
            "If the overlap is below a threshold (e.g., 50%), reject the result and either "
            "re-run the executor with the plan explicitly in context, or fail with a clear error.",
        ],
    },
    "silent_retry_masking": {
        "title": "Add post-retry state validation",
        "owner": "Development team",
        "description": (
            "After any retry succeeds, validate that the recovered result is "
            "consistent with the workflow's accumulated state:"
        ),
        "action_items": [
            "Compare the retried output against what was expected from the plan.",
            "Log the original failure alongside the retry result for audit purposes.",
            "If the retried result is missing data that the failed attempt partially gathered, flag it.",
        ],
    },
    "false_terminal_success": {
        "title": "Add an output quality gate",
        "owner": "Development team",
        "description": (
            "Before the workflow reports completion, validate that the output "
            "contains meaningful content:"
        ),
        "action_items": [
            "Check that key output fields (e.g., `summary`, `result`) are non-empty.",
            "If the output is empty or below a minimum length, raise an explicit error "
            "instead of returning a blank response.",
            "Consider adding a confidence score to the output so downstream systems "
            "can decide whether to use it.",
        ],
    },
    "retry_without_learning": {
        "title": "Implement adaptive retry logic",
        "owner": "Development team / Platform team",
        "description": (
            "Replace the current retry mechanism with one that adapts between attempts:"
        ),
        "action_items": [
            "Pass the error message from the failed attempt as context to the retry.",
            "Try alternative tools or reformulated inputs on subsequent attempts.",
            "Set a maximum retry count and fail explicitly if all attempts produce identical results.",
        ],
    },
}


def _build_root_causes(failure_types: set[str]) -> list[dict[str, str]]:
    """Build root cause dicts for the template."""
    causes = []
    for ft in ["state_drift", "silent_retry_masking", "false_terminal_success", "retry_without_learning"]:
        if ft in failure_types and ft in _ROOT_CAUSES:
            causes.append(_ROOT_CAUSES[ft])
    return causes


def _build_actions(failure_types: set[str]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Build recommended action dicts for the template.

    Returns (numbered_actions, observability_action).
    """
    actions: list[dict[str, Any]] = []
    num = 1
    for ft in ["state_drift", "silent_retry_masking", "false_terminal_success", "retry_without_learning"]:
        if ft in failure_types and ft in _ACTIONS:
            action = dict(_ACTIONS[ft])
            action["number"] = num
            actions.append(action)
            num += 1

    observability = {
        "number": num,
        "title": "Improve observability at workflow boundaries",
        "owner": "Development team / Platform team",
        "description": (
            "Add structured logging at each stage transition so that issues like "
            "these are easier to detect in future runs:"
        ),
        "action_items": [
            "Log the plan output and the executor's actual actions side by side.",
            "Log retry attempts with their inputs, outputs, and error messages.",
            "Log the final output content (or lack thereof) before marking the workflow complete.",
            "Consider adding automated alerts for empty outputs or high retry counts.",
        ],
    }

    return actions, observability
