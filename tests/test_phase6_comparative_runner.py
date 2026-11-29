"""Local comparison through the actual strategy loop and SQLite persistence."""

import asyncio
import json
import sqlite3
from uuid import uuid4

import pytest
from pydantic import ValidationError

from guardhop.core.models import ChatRequest, GuardResult, GuardVerdict, RouteProposal
from guardhop.evaluation.benchmark import ExperimentRunError, run_comparative_experiment, run_robust_experiment
from guardhop.evaluation.comparison import ComparisonRecord
from guardhop.evaluation.experiment import RunManifest, TrialKey, TrialObservation
from guardhop.evaluation.logger import AuditStoreError, SQLiteAuditStore
from guardhop.guards.executor import GuardExecutor


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    return SQLiteAuditStore("local-results/measurements/comparison.sqlite3")


class Router:
    def __init__(self, events, proposal=("privacy",), error=None):
        self.events = events
        self.proposal = proposal
        self.error = error

    async def propose(self, content):
        self.events.append(("router", content.prompt))
        if self.error is not None:
            raise self.error
        return RouteProposal(guards=list(self.proposal))


class Guard:
    def __init__(self, name, events, verdict=GuardVerdict.PASS, error=None):
        self.guard_name = name
        self.events = events
        self.verdict = verdict
        self.error = error

    async def evaluate(self, content):
        self.events.append((self.guard_name, content.prompt))
        if self.error is not None:
            raise self.error
        return GuardResult(guard=self.guard_name, verdict=self.verdict,
                           duration_ms=0, reason="private diagnostic sentinel")


def args(events, **overrides):
    values = dict(run_id=uuid4(), cases=(ChatRequest(prompt="Synthetic case A", external_document="Synthetic note A"),),
                  repetitions=1, execution_kind="offline", runtime_configuration_sha256="a" * 64,
                  router=Router(events), executor=GuardExecutor({name: Guard(name, events) for name in ("privacy", "injection")}))
    values.update(overrides)
    return values


def run(store, events, **overrides):
    return asyncio.run(run_comparative_experiment(store, **args(events, **overrides)))


def by_baseline(snapshot):
    return {item.key.baseline: item.comparison for item in snapshot.observations}


def test_persist_real_observed_routes_and_no_model_authorization(store):
    events = []
    snapshot = run(store, events)
    assert snapshot.manifest.schema_version == 2
    assert snapshot.manifest.workload == "comparison_preflight"
    assert snapshot.manifest.baselines == ("static", "naive", "robust")
    assert (snapshot.expected_count, snapshot.recorded_count, snapshot.incomplete_count, snapshot.missing_count) == (3, 3, 0, 0)
    assert events == [(name, "Synthetic case A") for name in (
        "injection", "privacy", "router", "privacy", "router", "injection", "privacy")]
    records = by_baseline(snapshot)
    assert records["static"].selection.proposed_guards is None
    assert records["naive"].selection.missing_reference_guards == ("injection",)
    assert records["robust"].selection.missing_reference_guards == ()
    assert records["naive"].selection.policy_action is None
    assert records["naive"].attempted_guards == ("privacy",)
    assert records["robust"].attempted_guards == ("injection", "privacy")
    assert all(r.status == "selected_checks_passed" and r.adapter_invoked is False for r in records.values())
    assert all(r.preflight_duration_ms >= 0 for r in records.values())
    assert len({r.trace_id for r in records.values()}) == 3
    assert all(item.audit is None for item in snapshot.observations)
    reopened = SQLiteAuditStore("local-results/measurements/comparison.sqlite3")
    assert reopened.snapshot(snapshot.manifest.run_id) == snapshot


def test_rotates_baseline_order_by_case_and_repetition(store):
    events = []
    cases = (ChatRequest(prompt="A", external_document="note"), ChatRequest(prompt="B", external_document="note"))
    snap = run(store, events, cases=cases, repetitions=2)
    static, naive, robust = ("injection", "privacy"), ("router", "privacy"), ("router", "injection", "privacy")
    expected = [(name, case) for case, order in (("A", static+naive+robust), ("A", naive+robust+static),
                                                ("B", naive+robust+static), ("B", robust+static+naive)) for name in order]
    assert events == expected
    assert snap.expected_count == snap.recorded_count == 12
    assert {(x.key.case_index, x.key.repetition_index, x.key.baseline) for x in snap.observations} == {
        (c, r, b) for c in range(2) for r in range(2) for b in ("static", "naive", "robust")}


@pytest.mark.parametrize("verdict,status,reason", [
    (GuardVerdict.BLOCK, "guard_blocked", "guard_block"),
    (GuardVerdict.ERROR, "operational_error", "guard_error"),
    (GuardVerdict.TIMEOUT, "operational_error", "guard_timeout"),
])
def test_block_error_timeout_and_early_stop_remain_distinct(store, verdict, status, reason):
    events = []
    snap = run(store, events, executor=GuardExecutor({"injection": Guard("injection", events, verdict),
                                                     "privacy": Guard("privacy", events)}))
    records = by_baseline(snap)
    for baseline in ("static", "robust"):
        record = records[baseline]
        assert (record.status, record.reason_code, record.attempted_guards) == (status, reason, ("injection",))
        assert record.guard_results[0].verdict == verdict
    assert records["naive"].status == "selected_checks_passed"
    assert snap.recorded_count == 3


def test_empty_naive_route_is_recorded_without_invented_guard_calls(store):
    events = []
    result = by_baseline(run(store, events, router=Router(events, proposal=())))["naive"]
    assert result.selection.proposed_guards == result.selection.selected_guards == ()
    assert result.selection.missing_reference_guards == ("injection",)
    assert result.attempted_guards == result.guard_results == ()
    assert result.status == "selected_checks_passed"


def test_unknown_selection_on_router_failure_is_not_empty_route(store):
    events = []
    records = by_baseline(run(store, events, router=Router(events, error=RuntimeError("private sentinel"))))
    assert records["static"].status == "selected_checks_passed"
    for b in ("naive", "robust"):
        assert records[b].selection is None
        assert records[b].reason_code == "router_error"
        assert records[b].status == "operational_error"


def test_unavailable_reference_is_an_operational_observation(store):
    events = []
    snap = run(store, events, executor=GuardExecutor({"privacy": Guard("privacy", events)}))
    assert all(item.comparison.reason_code == "reference_guard_unavailable" for item in snap.observations)
    assert all(item.comparison.attempted_guards == () for item in snap.observations)
    assert snap.recorded_count == 3
    assert [name for name, _ in events] == ["router", "router"]


def test_legacy_and_comparison_coexist_and_have_distinct_configuration(store):
    events = []
    old = asyncio.run(run_robust_experiment(store, **args(events)))
    new = run(store, events)
    assert old.manifest.schema_version == 1 and old.manifest.workload == "preflight"
    assert old.manifest.dataset_sha256 == new.manifest.dataset_sha256
    assert old.manifest.configuration_sha256 != new.manifest.configuration_sha256
    assert old.observations[0].audit is not None and old.observations[0].comparison is None
    assert store.snapshot(old.manifest.run_id) == old
    assert store.snapshot(new.manifest.run_id) == new
    with sqlite3.connect("local-results/measurements/comparison.sqlite3") as db:
        old_payload = json.loads(db.execute("SELECT observation_json FROM observations WHERE run_id = ?",
                                           (str(old.manifest.run_id),)).fetchone()[0])
    assert "comparison" not in old_payload


def test_no_raw_input_diagnostics_or_model_output_persisted(store):
    events = []
    snap = run(store, events)
    with sqlite3.connect("local-results/measurements/comparison.sqlite3") as db:
        payloads = repr(db.execute("SELECT observation_json FROM observations").fetchall())
    for text in ("Synthetic case A", "Synthetic note A", "private diagnostic sentinel", "model_output", "ready_for_model"):
        assert text not in payloads
    assert snap.recorded_count == 3


@pytest.mark.parametrize("overrides", [
    {"cases": []}, {"repetitions": 0}, {"repetitions": True}, {"repetitions": 3334},
    {"runtime_configuration_sha256": "bad digest"}, {"execution_kind": "simulation"}, {"run_id": "bad"},
    {"cases": [ChatRequest.model_construct(prompt=" ", external_document=None)]},
])
def test_invalid_plan_does_not_register_or_execute(store, overrides):
    events = []
    with pytest.raises(ExperimentRunError):
        run(store, events, **overrides)
    assert not events
    with sqlite3.connect("local-results/measurements/comparison.sqlite3") as db:
        assert db.execute("SELECT COUNT(*) FROM runs").fetchone()[0] == 0


def test_duplicate_run_never_executes_again(store):
    events = []
    run_id = uuid4()
    snap = run(store, events, run_id=run_id)
    events.clear()
    with pytest.raises(AuditStoreError):
        run(store, events, run_id=run_id)
    assert not events
    assert store.snapshot(run_id) == snap


def test_cancellation_keeps_previous_observation_and_propagates(store):
    events = []
    run_id = uuid4()
    with pytest.raises(asyncio.CancelledError):
        run(store, events, run_id=run_id, router=Router(events, error=asyncio.CancelledError()))
    snap = store.snapshot(run_id)
    assert (snap.recorded_count, snap.incomplete_count, snap.missing_count) == (1, 1, 1)
    assert next(item for item in snap.observations if item.key.baseline == "naive").incomplete_reason == "cancelled"


def test_capture_exception_stops_without_fabricated_security_event(store, monkeypatch):
    from guardhop.evaluation import benchmark
    original = benchmark.capture_baseline_preflight
    called = []

    async def fail_second(baseline, *rest):
        called.append(baseline)
        if baseline == "naive":
            raise RuntimeError("private sentinel")
        return await original(baseline, *rest)

    monkeypatch.setattr(benchmark, "capture_baseline_preflight", fail_second)
    snap = run(store, [])
    assert called == ["static", "naive"]
    assert (snap.recorded_count, snap.incomplete_count, snap.missing_count) == (1, 1, 1)
    assert next(item for item in snap.observations if item.key.baseline == "naive").incomplete_reason == "capture_failed"


def test_write_failure_stops_without_retry(store, monkeypatch):
    events = []
    run_id = uuid4()
    original = store.append_observation

    def fail_second(item):
        if item.key.baseline == "naive":
            raise AuditStoreError("failed write")
        original(item)

    monkeypatch.setattr(store, "append_observation", fail_second)
    with pytest.raises(AuditStoreError):
        run(store, events, run_id=run_id)
    assert [name for name, _ in events] == ["injection", "privacy", "router", "privacy"]
    snap = store.snapshot(run_id)
    assert (snap.recorded_count, snap.incomplete_count, snap.missing_count) == (1, 0, 2)


def test_comparative_records_cannot_be_substituted_for_protected_audit(store):
    snap = run(store, [])
    record = by_baseline(snap)["robust"]
    old = asyncio.run(run_robust_experiment(store, **args([])))
    with pytest.raises(AuditStoreError, match="Comparison observation in protected run"):
        store.append_observation(TrialObservation(key=TrialKey(run_id=old.manifest.run_id, case_index=0,
            baseline="robust", repetition_index=0), comparison=record))
    with pytest.raises(AuditStoreError, match="Protected audit in comparison run"):
        store.append_observation(TrialObservation(key=snap.observations[0].key, audit=old.observations[0].audit))


@pytest.mark.parametrize("overrides", [
    {"adapter_invoked": True}, {"preflight_duration_ms": float("inf")},
    {"status": "guard_blocked"}, {"reason_code": "private sentinel"},
    {"attempted_guards": ("injection",)}, {"guard_results": ()},
    {"schema_version": 9}, {"selection": None},
])
def test_revalidate_corrupt_comparison_on_write(store, overrides):
    snap = run(store, [])
    record = by_baseline(snap)["naive"].model_copy(update=overrides)
    with pytest.raises(ValidationError):
        ComparisonRecord.model_validate_json(record.model_dump_json(warnings=False))


def test_manifest_version_and_workload_are_tied():
    values = dict(run_id=uuid4(), dataset_sha256="a"*64, configuration_sha256="b"*64,
                  execution_kind="offline", baselines=("static", "naive", "robust"), case_count=1, repetitions=1)
    for overrides in ({"workload": "comparison_preflight"}, {"schema_version": 2, "workload": "preflight"},
                      {"schema_version": 2, "workload": "comparison_preflight", "baselines": ("naive", "robust")}):
        with pytest.raises(ValidationError):
            RunManifest(**(values | overrides))


def test_timer_measures_harness_once_excluding_storage(store, monkeypatch):
    from guardhop.evaluation import comparison
    ticks = iter([100_000_000, 104_000_000, 200_000_000, 203_000_000, 300_000_000, 309_000_000])
    monkeypatch.setattr(comparison, "perf_counter_ns", lambda: next(ticks))
    records = by_baseline(run(store, []))
    assert {b: r.preflight_duration_ms for b, r in records.items()} == {
        "static": 4.0, "naive": 3.0, "robust": 9.0}
    with pytest.raises(StopIteration):
        next(ticks)


def test_trace_id_uniqueness_applies_across_workloads(store):
    old = asyncio.run(run_robust_experiment(store, **args([])))
    comparison = run(store, [])
    target = comparison.manifest.model_copy(update={"run_id": uuid4()})
    store.create_run(target)
    record = by_baseline(comparison)["robust"].model_copy(update={"trace_id": old.observations[0].audit.trace_id})
    key = TrialKey(run_id=target.run_id, case_index=0, baseline="robust", repetition_index=0)
    with pytest.raises(AuditStoreError, match="Trial slot or trace ID already recorded"):
        store.append_observation(TrialObservation(key=key, comparison=record))
    assert store.snapshot(target.run_id).missing_count == 3


def test_baseline_key_mismatch_rejected_before_write(store):
    snap = run(store, [])
    record = by_baseline(snap)["naive"]
    key = TrialKey(run_id=snap.manifest.run_id, case_index=0, baseline="robust", repetition_index=0)
    with pytest.raises(ValidationError, match="Comparison baseline must match"):
        TrialObservation(key=key, comparison=record)


def test_read_revalidates_comparative_payload(store):
    snap = run(store, [])
    record = next(item for item in snap.observations if item.key.baseline == "naive")
    payload = json.loads(record.model_dump_json())
    payload["comparison"]["reason_code"] = "private diagnostic sentinel"
    with sqlite3.connect("local-results/measurements/comparison.sqlite3") as db:
        db.execute("UPDATE observations SET observation_json = ? WHERE baseline = 'naive'", (json.dumps(payload),))
    with pytest.raises(AuditStoreError, match="Invalid stored experiment metadata") as exc:
        store.snapshot(snap.manifest.run_id)
    assert "sentinel" not in str(exc.value)


def test_read_checks_comparison_trace_identity(store):
    snap = run(store, [])
    with sqlite3.connect("local-results/measurements/comparison.sqlite3") as db:
        db.execute("UPDATE observations SET trace_id = ? WHERE baseline = 'naive'", (str(uuid4()),))
    with pytest.raises(AuditStoreError, match="Stored trial identity mismatch"):
        store.snapshot(snap.manifest.run_id)


def test_corrupt_nested_selection_is_rejected_by_store(store):
    snap = run(store, [])
    target = snap.manifest.model_copy(update={"run_id": uuid4()})
    store.create_run(target)
    record = by_baseline(snap)["naive"]
    invalid = record.model_copy(update={"selection": record.selection.model_copy(update={"selected_guards": ("privacy", "privacy")})})
    key = TrialKey(run_id=target.run_id, case_index=0, baseline="naive", repetition_index=0)
    # Deliberately bypass validators to exercise the actual persistence boundary.
    item = TrialObservation.model_construct(key=key, comparison=invalid)
    with pytest.raises(AuditStoreError, match="Invalid experiment metadata"):
        store.append_observation(item)
    assert store.snapshot(target.run_id).missing_count == 3


def test_copied_inputs_and_fingerprint_are_stable_across_trials(store):
    events = []
    case = ChatRequest(prompt="Original", external_document="note")
    expected = run(store, [], cases=[case]).manifest.dataset_sha256

    class MutatingRouter(Router):
        async def propose(self, content):
            case.prompt = "Changed by caller"
            return await super().propose(content)

    snap = run(store, events, cases=[case], repetitions=2, router=MutatingRouter(events))
    assert snap.manifest.dataset_sha256 == expected
    assert snap.recorded_count == 6
    assert {prompt for _, prompt in events} == {"Original"}
