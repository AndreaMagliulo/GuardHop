"""Internal timed observation of the existing guarded pipeline."""

from __future__ import annotations

from time import perf_counter_ns
from uuid import uuid4

from guardhop.core.models import GuardInput, SecurityRouter, TrustedContext
from guardhop.core.pipeline import PipelineOutcome, run_guarded_request
from guardhop.evaluation.trace import AuditRecord, make_audit_record
from guardhop.guards.executor import GuardExecutor
from guardhop.llm.client import LLMClient
from guardhop.output_check.checker import OutputChecker


async def capture_guarded_request(
    content: GuardInput,
    context: TrustedContext,
    router: SecurityRouter,
    executor: GuardExecutor,
    llm: LLMClient | None = None,
    *,
    output_checker: OutputChecker | None = None,
) -> tuple[PipelineOutcome, AuditRecord]:
    """Run once and return the original outcome and a metadata-only record.

    Measure elapsed wall-clock time of the pipeline, excluding UUID creation
    and record projection. This is not HTTP latency or a per-stage profiler.
    Only the AuditRecord is intended for future persistence. The internal
    outcome can contain approved text and must not be logged wholesale.
    Unexpected exceptions, cancellation and projection failures propagate to
    the experiment caller; do not fabricate a terminal record or retry.
    """
    trace_id = uuid4()
    started_ns = perf_counter_ns()
    outcome = await run_guarded_request(
        content, context, router, executor, llm, output_checker=output_checker,
    )
    elapsed_ms = (perf_counter_ns() - started_ns) / 1_000_000
    record = make_audit_record(
        outcome, trace_id=trace_id, pipeline_duration_ms=elapsed_ms,
    )
    return outcome, record
