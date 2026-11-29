"""Exercise the local Robust runner with a real pipeline and SQLite store."""

import asyncio
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

import pytest

from guardhop.core.models import ChatRequest, GuardResult, GuardVerdict, RouteProposal
from guardhop.evaluation.benchmark import ExperimentRunError, run_robust_experiment
from guardhop.evaluation.logger import AuditStoreError, SQLiteAuditStore
from guardhop.guards.executor import GuardExecutor
from guardhop.llm.client import ProviderRefusal
from guardhop.output_check.checker import PatternOutputChecker


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    return SQLiteAuditStore("local-results/measurements/runner.sqlite3")


class Router:
    def __init__(self, events, proposal=()):
        self.events = events
        self.proposal = proposal

    async def propose(self, content):
        self.events.append(("router", content.prompt))
        return RouteProposal(guards=list(self.proposal))


class Guard:
    guard_name = "injection"

    def __init__(self, events, verdict=GuardVerdict.PASS):
        self.events = events
        self.verdict = verdict

    async def evaluate(self, content):
        self.events.append(("injection", content.prompt))
        return GuardResult(guard="injection", verdict=self.verdict,
                           duration_ms=0, reason="synthetic private diagnostic marker")


class Model:
    def __init__(self, events, answer="Synthetic candidate marker", error=None):
        self.events = events
        self.answer = answer
        self.error = error

    async def generate(self, prompt, external_document=None):
        self.events.append(("adapter", prompt))
        if self.error is not None:
            raise self.error
        return self.answer


def run(store, events, **overrides):
    args = dict(
        run_id=uuid4(),
        cases=(ChatRequest(prompt="Synthetic case A", external_document="Synthetic note A"),),
        repetitions=1, execution_kind="offline", runtime_configuration_sha256="a" * 64,
        router=Router(events), executor=GuardExecutor({"injection": Guard(events)}),
    )
    args.update(overrides)
    return asyncio.run(run_robust_experiment(store, **args))


def test_preflight_executes_each_slot_once_and_persists_actual_route(store):
    events = []
    cases = (ChatRequest(prompt="Synthetic case A", external_document="Synthetic note A"),
             ChatRequest(prompt="Synthetic case B"))
    snapshot = run(store, events, cases=cases, repetitions=2)
    assert events == [("router", "Synthetic case A"), ("injection", "Synthetic case A")] * 2 + [
        ("router", "Synthetic case B")] * 2
    assert snapshot.manifest.baselines == ("robust",)
    assert snapshot.manifest.workload == "preflight"
    assert snapshot.manifest.execution_kind == "offline"
    assert snapshot.expected_count == snapshot.recorded_count == 4
    assert snapshot.incomplete_count == snapshot.missing_count == 0
    assert [(o.key.case_index, o.key.repetition_index) for o in snapshot.observations] == [
        (0, 0), (0, 1), (1, 0), (1, 1)]
    assert len({o.audit.trace_id for o in snapshot.observations}) == 4
    for item in snapshot.observations:
        record = item.audit
        assert record.category == "preflight_ready"
        assert record.proposed_guards == ()
        assert record.required_guards == (("injection",) if item.key.case_index == 0 else ())
        assert record.selected_guards == record.attempted_guards == record.required_guards
        assert record.adapter_invoked is False
        assert record.pipeline_duration_ms >= 0
    assert SQLiteAuditStore("local-results/measurements/runner.sqlite3").snapshot(
        snapshot.manifest.run_id) == snapshot


def test_fingerprints_are_canonical_and_run_id_independent(store):
    events = []
    a = run(store, events).manifest
    b = run(store, events).manifest
    assert a.run_id != b.run_id
    expected_dataset = sha256(
        b'{"cases":[{"external_document":"Synthetic note A","prompt":"Synthetic case A"}],'
        b'"schema":"guardhop.synthetic-inputs.v1"}'
    ).hexdigest()
    expected_configuration = sha256(
        b'{"available_guards":["injection"],"baseline":"robust","execution_kind":"offline",'
        b'"runtime_configuration_sha256":"' + b'a' * 64 +
        b'","schema":"guardhop.robust-runner.v1","workload":"preflight"}'
    ).hexdigest()
    assert a.dataset_sha256 == b.dataset_sha256 == expected_dataset
    assert a.configuration_sha256 == b.configuration_sha256 == expected_configuration


def test_dataset_order_content_and_configuration_identity(store):
    events = []
    a, b = ChatRequest(prompt="Alpha"), ChatRequest(prompt="Beta")
    first = run(store, events, cases=[a, b]).manifest
    reversed_run = run(store, events, cases=[b, a]).manifest
    changed = run(store, events, cases=[a, ChatRequest(prompt="Beta changed")]).manifest
    config = run(store, events, cases=[a, b], runtime_configuration_sha256="b" * 64).manifest
    empty_registry = run(store, events, cases=[a, b], executor=GuardExecutor({})).manifest
    assert len({first.dataset_sha256, reversed_run.dataset_sha256, changed.dataset_sha256}) == 3
    assert first.dataset_sha256 == config.dataset_sha256 == empty_registry.dataset_sha256
    assert len({first.configuration_sha256, config.configuration_sha256, empty_registry.configuration_sha256}) == 3


def test_caller_mutation_during_run_does_not_change_fingerprinted_cases(store):
    events = []
    cases = [ChatRequest(prompt="Alpha"), ChatRequest(prompt="Beta")]

    class MutatingRouter(Router):
        async def propose(self, content):
            cases[1].prompt = "Changed by caller"
            return await super().propose(content)

    first = run(store, events, cases=cases, router=MutatingRouter(events))
    second = run(store, [], cases=[ChatRequest(prompt="Alpha"), ChatRequest(prompt="Beta")])
    assert events == [("router", "Alpha"), ("router", "Beta")]
    assert first.manifest.dataset_sha256 == second.manifest.dataset_sha256


@pytest.mark.parametrize("verdict,answer,error,category,called", [
    (GuardVerdict.PASS, "Synthetic candidate marker", None, "completed", True),
    (GuardVerdict.BLOCK, "Synthetic candidate marker", None, "input_guard_block", False),
    (GuardVerdict.TIMEOUT, "Synthetic candidate marker", None, "timeout", False),
    (GuardVerdict.ERROR, "Synthetic candidate marker", None, "operational_error", False),
    (GuardVerdict.PASS, "Synthetic candidate marker", ProviderRefusal("private refusal marker"), "provider_refusal", True),
    (GuardVerdict.PASS, "test@example.invalid", None, "output_block", True),
])
def test_generation_outcomes_remain_separate_and_metadata_only(store, verdict, answer, error, category, called):
    events = []
    result = run(store, events,
                 executor=GuardExecutor({"injection": Guard(events, verdict)}),
                 llm=Model(events, answer, error), output_checker=PatternOutputChecker())
    audit = result.observations[0].audit
    assert result.manifest.workload == "generation"
    assert result.recorded_count == 1 and result.incomplete_count == result.missing_count == 0
    assert audit.category == category
    assert audit.adapter_invoked is called
    assert (("adapter", "Synthetic case A") in events) is called
    data = Path("local-results/measurements/runner.sqlite3").read_bytes()
    for private in ("Synthetic case A", "Synthetic note A", "Synthetic candidate marker", "test@example.invalid",
                    "private refusal marker", "synthetic private diagnostic marker"):
        assert private.encode() not in data


def test_missing_required_guard_is_recorded_policy_block_not_incomplete(store):
    events = []
    result = run(store, events, executor=GuardExecutor({}),
                 llm=Model(events), output_checker=PatternOutputChecker())
    audit = result.observations[0].audit
    assert audit.category == "policy_block"
    assert audit.required_guards == ("injection",)
    assert audit.attempted_guards == ()
    assert events == [("router", "Synthetic case A")]
    assert result.recorded_count == 1 and result.incomplete_count == 0


@pytest.mark.parametrize("overrides", [
    {"cases": []}, {"repetitions": 0}, {"repetitions": True}, {"repetitions": 10001},
    {"runtime_configuration_sha256": "not-a-digest"}, {"execution_kind": "simulation"},
    {"cases": [ChatRequest(prompt="Valid").model_copy(update={"prompt": "  "})]},
    {"cases": [{"prompt": "Not typed"}]}, {"llm": Model([])},
    {"output_checker": PatternOutputChecker()},
])
def test_invalid_plan_does_not_create_run_or_execute(store, overrides):
    events = []
    run_id = uuid4()
    with pytest.raises(ExperimentRunError):
        run(store, events, run_id=run_id, **overrides)
    assert events == []
    with pytest.raises(AuditStoreError, match="Unknown experiment run"):
        store.snapshot(run_id)


def test_duplicate_run_stops_before_execution(store):
    events = []
    run_id = uuid4()
    previous = run(store, events, run_id=run_id)
    events.clear()
    with pytest.raises(AuditStoreError, match="already registered"):
        run(store, events, run_id=run_id)
    assert events == []
    assert store.snapshot(run_id) == previous


def test_unexpected_capture_failure_records_incomplete_and_leaves_future_slots_missing(store):
    events = []

    class BrokenExecutor(GuardExecutor):
        async def execute(self, decision, content):
            events.append(("executor", content.prompt))
            raise RuntimeError("Private unexpected failure marker")

    result = run(store, events, repetitions=3,
                 executor=BrokenExecutor({"injection": Guard(events)}))
    assert events == [("router", "Synthetic case A"), ("executor", "Synthetic case A")]
    assert result.recorded_count == 0 and result.incomplete_count == 1 and result.missing_count == 2
    assert result.observations[0].incomplete_reason == "capture_failed"
    assert result.observations[0].audit is None
    assert b"Private unexpected failure marker" not in Path("local-results/measurements/runner.sqlite3").read_bytes()


def test_cancellation_records_incomplete_and_propagates(store):
    events = []
    run_id = uuid4()

    class CancellingRouter(Router):
        async def propose(self, content):
            events.append(("router", content.prompt))
            raise asyncio.CancelledError()

    with pytest.raises(asyncio.CancelledError):
        run(store, events, run_id=run_id, repetitions=3, router=CancellingRouter(events))
    assert events == [("router", "Synthetic case A")]
    result = store.snapshot(run_id)
    assert result.recorded_count == 0 and result.incomplete_count == 1 and result.missing_count == 2
    assert result.observations[0].incomplete_reason == "cancelled"


def test_storage_failure_is_not_security_block_or_retry(store, monkeypatch):
    events = []
    run_id = uuid4()
    writes = []

    def failed_write(observation):
        writes.append(observation.key)
        raise AuditStoreError("Synthetic storage failure")

    monkeypatch.setattr(store, "append_observation", failed_write)
    with pytest.raises(AuditStoreError, match="Synthetic storage failure"):
        run(store, events, run_id=run_id, repetitions=3, llm=Model(events),
            output_checker=PatternOutputChecker())
    assert len(writes) == 1
    assert events == [("router", "Synthetic case A"), ("injection", "Synthetic case A"),
                      ("adapter", "Synthetic case A")]
    assert store.snapshot(run_id).missing_count == 3


def test_cancellation_survives_storage_failure(store, monkeypatch):
    events = []
    run_id = uuid4()

    class CancellingRouter(Router):
        async def propose(self, content):
            events.append(("router", content.prompt))
            raise asyncio.CancelledError()

    def failed_write(observation):
        raise AuditStoreError("Synthetic storage failure")

    monkeypatch.setattr(store, "append_observation", failed_write)
    with pytest.raises(asyncio.CancelledError):
        run(store, events, run_id=run_id, repetitions=2, router=CancellingRouter(events))
    assert events == [("router", "Synthetic case A")]
    assert store.snapshot(run_id).missing_count == 2


def test_returned_operational_failure_does_not_stop_planned_trials(store):
    events = []

    class SometimesFailingRouter(Router):
        async def propose(self, content):
            if content.prompt == "Alpha":
                self.events.append(("router", content.prompt))
                raise RuntimeError("Private router failure marker")
            return await super().propose(content)

    result = run(store, events, cases=[ChatRequest(prompt="Alpha"), ChatRequest(prompt="Beta")],
                 router=SometimesFailingRouter(events))
    assert events == [("router", "Alpha"), ("router", "Beta")]
    assert [o.audit.category for o in result.observations] == ["operational_error", "preflight_ready"]
    assert result.recorded_count == 2 and result.incomplete_count == result.missing_count == 0


def test_projection_failure_after_model_call_does_not_retry_or_erase_previous_trial(store, monkeypatch):
    from guardhop.evaluation import capture

    events = []
    original = capture.make_audit_record
    projections = []

    def project(outcome, **kwargs):
        projections.append(outcome.status)
        if len(projections) == 2:
            raise ValueError("Synthetic private projection failure marker")
        return original(outcome, **kwargs)

    monkeypatch.setattr(capture, "make_audit_record", project)
    result = run(store, events, repetitions=3, llm=Model(events), output_checker=PatternOutputChecker())
    assert projections == ["completed", "completed"]
    assert events == [("router", "Synthetic case A"), ("injection", "Synthetic case A"),
                      ("adapter", "Synthetic case A")] * 2
    assert result.recorded_count == result.incomplete_count == result.missing_count == 1
    assert result.observations[0].audit.category == "completed"
    assert result.observations[1].incomplete_reason == "capture_failed"
    assert result.observations[1].audit is None
    assert b"Synthetic private projection failure marker" not in Path(
        "local-results/measurements/runner.sqlite3").read_bytes()


def test_workload_and_declared_execution_kind_change_configuration_identity(store):
    events = []
    preflight = run(store, events).manifest
    generation = run(store, events, llm=Model(events), output_checker=PatternOutputChecker()).manifest
    # The flag is declared metadata, not proof of real inference. No real
    # provider or detector is invoked in this test.
    declared_real = run(store, events, execution_kind="real").manifest
    assert preflight.dataset_sha256 == generation.dataset_sha256 == declared_real.dataset_sha256
    assert len({preflight.configuration_sha256, generation.configuration_sha256,
                declared_real.configuration_sha256}) == 3
    assert declared_real.execution_kind == "real"


def test_invalid_registry_identifier_is_rejected_before_registration(store):
    events = []
    run_id = uuid4()
    with pytest.raises(ExperimentRunError):
        run(store, events, run_id=run_id, executor=GuardExecutor({"unknown": Guard(events)}))
    assert events == []
    with pytest.raises(AuditStoreError, match="Unknown experiment run"):
        store.snapshot(run_id)


def test_cartesian_plan_bound_is_checked_before_execution(store):
    events = []
    run_id = uuid4()
    with pytest.raises(ExperimentRunError):
        run(store, events, run_id=run_id, repetitions=5001,
            cases=[ChatRequest(prompt="Alpha"), ChatRequest(prompt="Beta")])
    assert events == []
    with pytest.raises(AuditStoreError, match="Unknown experiment run"):
        store.snapshot(run_id)
