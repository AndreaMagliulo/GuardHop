"""Local SQLite persistence contract for metadata-only experiment observations."""

import sqlite3
from contextlib import closing
from uuid import uuid4

import pytest
from pydantic import ValidationError

from guardhop.core.models import GuardVerdict
from guardhop.evaluation.experiment import RunManifest, TrialKey, TrialObservation
from guardhop.evaluation.logger import AuditStoreError, SQLiteAuditStore
from guardhop.evaluation.trace import AuditGuardResult, AuditReason, AuditRecord


@pytest.fixture
def database_path(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    return tmp_path / "local-results" / "measurements" / "audit.sqlite3"


def manifest(**overrides):
    values = dict(
        run_id=uuid4(), dataset_sha256="a" * 64, configuration_sha256="b" * 64,
        execution_kind="offline", workload="generation",
        baselines=("static", "naive", "robust"), case_count=2, repetitions=2,
    )
    values.update(overrides)
    return RunManifest(**values)


def key(run, **overrides):
    values = dict(run_id=run.run_id, case_index=0, baseline="robust", repetition_index=0)
    values.update(overrides)
    return TrialKey(**values)


def blocked_audit(**overrides):
    values = dict(
        trace_id=uuid4(), pipeline_duration_ms=3.25, pipeline_status="blocked",
        reason_code=AuditReason.GUARD_BLOCK, category="input_guard_block",
        proposed_guards=(), required_guards=("injection",), selected_guards=("injection",),
        policy_action="continue", attempted_guards=("injection",),
        guard_results=(AuditGuardResult(guard="injection", verdict=GuardVerdict.BLOCK,
                                        duration_ms=2.0),),
        adapter_invoked=False, output_checker_verdict=None,
    )
    values.update(overrides)
    return AuditRecord(**values)


def observed(run, **key_overrides):
    return TrialObservation(key=key(run, **key_overrides), audit=blocked_audit())


def test_persists_manifest_and_observations_across_reopen(database_path):
    store = SQLiteAuditStore(database_path)
    run = manifest()
    store.create_run(run)
    first = observed(run)
    second = TrialObservation(key=key(run, baseline="naive"), audit=blocked_audit(
        pipeline_status="blocked", category="provider_refusal",
        reason_code=AuditReason.PROVIDER_REFUSAL, adapter_invoked=True,
        proposed_guards=(), required_guards=(), selected_guards=(),
        attempted_guards=(), guard_results=(),
    ))
    incomplete = TrialObservation(key=key(run, repetition_index=1), incomplete_reason="capture_failed")
    for observation in (first, incomplete, second):
        store.append_observation(observation)

    reopened = SQLiteAuditStore(database_path)
    snapshot = reopened.snapshot(run.run_id)
    assert snapshot.manifest == run
    assert snapshot.observations == (second, first, incomplete)
    assert snapshot.expected_count == 12
    assert snapshot.recorded_count == 2  # A block and a provider refusal are both observations.
    assert snapshot.incomplete_count == 1
    assert snapshot.missing_count == 9
    assert snapshot.observations[0].audit.category == "provider_refusal"
    assert snapshot.observations[2].audit is None
    assert snapshot.observations[2].incomplete_reason == "capture_failed"


def test_new_run_has_missing_slots_not_security_outcomes(database_path):
    store = SQLiteAuditStore(database_path)
    run = manifest(baselines=("robust",), case_count=1, repetitions=3)
    store.create_run(run)
    snapshot = store.snapshot(run.run_id)
    assert snapshot.expected_count == snapshot.missing_count == 3
    assert snapshot.recorded_count == snapshot.incomplete_count == 0
    assert snapshot.observations == ()


def test_duplicate_run_cannot_overwrite_manifest(database_path):
    store = SQLiteAuditStore(database_path)
    run = manifest()
    store.create_run(run)
    with pytest.raises(AuditStoreError):
        store.create_run(run.model_copy(update={"case_count": 5}))
    assert store.snapshot(run.run_id).manifest == run


def test_duplicate_slot_cannot_replace_record_or_incomplete_marker(database_path):
    store = SQLiteAuditStore(database_path)
    run = manifest()
    store.create_run(run)
    first = observed(run)
    store.append_observation(first)
    with pytest.raises(AuditStoreError):
        store.append_observation(TrialObservation(key=first.key, incomplete_reason="cancelled"))
    assert store.snapshot(run.run_id).observations == (first,)
    incomplete = TrialObservation(key=key(run, repetition_index=1), incomplete_reason="cancelled")
    store.append_observation(incomplete)
    with pytest.raises(AuditStoreError):
        store.append_observation(observed(run, repetition_index=1))
    assert store.snapshot(run.run_id).observations == (first, incomplete)


def test_trace_id_cannot_be_reused_in_another_slot_or_run(database_path):
    store = SQLiteAuditStore(database_path)
    run, other = manifest(), manifest()
    store.create_run(run)
    store.create_run(other)
    first = observed(run)
    store.append_observation(first)
    for trial_key in (key(run, repetition_index=1), key(other)):
        with pytest.raises(AuditStoreError):
            store.append_observation(TrialObservation(key=trial_key, audit=first.audit))
    assert store.snapshot(run.run_id).observations == (first,)
    assert store.snapshot(other.run_id).missing_count == 12


@pytest.mark.parametrize("overrides", [
    {"case_index": 2}, {"repetition_index": 2}, {"baseline": "static"},
])
def test_slot_must_belong_to_declared_run(database_path, overrides):
    store = SQLiteAuditStore(database_path)
    run = manifest(baselines=("robust",))
    store.create_run(run)
    with pytest.raises(AuditStoreError):
        store.append_observation(observed(run, **overrides))
    assert store.snapshot(run.run_id).missing_count == 4


def test_unknown_run_is_not_an_empty_successful_run(database_path):
    store = SQLiteAuditStore(database_path)
    run = manifest()
    with pytest.raises(AuditStoreError):
        store.append_observation(observed(run))
    with pytest.raises(AuditStoreError):
        store.snapshot(run.run_id)


@pytest.mark.parametrize("overrides", [
    {"dataset_sha256": "synthetic private text"}, {"configuration_sha256": "A" * 64},
    {"baselines": ()}, {"baselines": ("robust", "robust")},
    {"case_count": 0}, {"repetitions": True}, {"execution_kind": "simulation"},
    {"workload": "unknown"}, {"schema_version": 2},
])
def test_invalid_manifest_is_rejected(overrides):
    with pytest.raises(ValidationError):
        manifest(**overrides)


@pytest.mark.parametrize("overrides", [
    {"case_index": -1}, {"repetition_index": "0"}, {"baseline": "unsafe"},
])
def test_invalid_key_is_rejected(overrides):
    with pytest.raises(ValidationError):
        key(manifest(), **overrides)


def test_observation_requires_exactly_one_audit_or_incomplete_reason():
    trial_key = key(manifest())
    with pytest.raises(ValidationError):
        TrialObservation(key=trial_key)
    with pytest.raises(ValidationError):
        TrialObservation(key=trial_key, audit=blocked_audit(), incomplete_reason="cancelled")
    with pytest.raises(ValidationError):
        TrialObservation(key=trial_key, incomplete_reason="private diagnostic text")
    with pytest.raises(ValidationError):
        TrialObservation(key=trial_key, audit=blocked_audit(), prompt="private text")


def test_store_revalidates_bypassed_pydantic_construction(database_path):
    store = SQLiteAuditStore(database_path)
    run = manifest()
    store.create_run(run)
    invalid = blocked_audit().model_copy(update={"reason_code": "synthetic-private-diagnostic"})
    # model_copy(update=...) deliberately bypasses Pydantic validation.
    with pytest.raises(AuditStoreError) as caught:
        store.append_observation(TrialObservation(key=key(run), audit=invalid))
    assert "synthetic-private-diagnostic" not in str(caught.value)
    assert store.snapshot(run.run_id).observations == ()
    assert b"synthetic-private-diagnostic" not in database_path.read_bytes()


def test_workloads_are_not_silently_mixed(database_path):
    store = SQLiteAuditStore(database_path)
    generation = manifest()
    preflight = manifest(workload="preflight")
    store.create_run(generation)
    store.create_run(preflight)
    ready = blocked_audit(
        pipeline_status="ready_for_model", category="preflight_ready",
        reason_code=AuditReason.PREFLIGHT_READY, proposed_guards=(), required_guards=(),
        selected_guards=(), attempted_guards=(), guard_results=(),
    )
    completed = blocked_audit(
        pipeline_status="completed", category="completed", reason_code=AuditReason.OUTPUT_PASS,
        adapter_invoked=True, output_checker_verdict=GuardVerdict.PASS,
        proposed_guards=(), required_guards=(), selected_guards=(),
        attempted_guards=(), guard_results=(),
    )
    with pytest.raises(AuditStoreError):
        store.append_observation(TrialObservation(key=key(generation), audit=ready))
    with pytest.raises(AuditStoreError):
        store.append_observation(TrialObservation(key=key(preflight), audit=completed))
    store.append_observation(TrialObservation(key=key(preflight), audit=ready))
    store.append_observation(TrialObservation(key=key(generation), audit=completed))
    assert store.snapshot(preflight.run_id).observations[0].audit == ready
    assert store.snapshot(generation.run_id).observations[0].audit == completed


def test_separate_runs_do_not_share_observations(database_path):
    store = SQLiteAuditStore(database_path)
    run, other = manifest(), manifest(execution_kind="real", configuration_sha256="c" * 64)
    store.create_run(run)
    store.create_run(other)
    first = observed(run)
    store.append_observation(first)
    assert store.snapshot(run.run_id).observations == (first,)
    assert store.snapshot(other.run_id).observations == ()


def test_database_restricted_to_local_results(database_path, tmp_path):
    for path in (tmp_path / "outside.sqlite3", tmp_path / "local-results",
                 tmp_path / "local-results" / ".." / "outside.sqlite3",
                 tmp_path / "local-results" / "wrong.txt"):
        with pytest.raises(AuditStoreError):
            SQLiteAuditStore(path)
    assert not (tmp_path / "outside.sqlite3").exists()
    assert not (tmp_path / "local-results").exists()


def test_symlink_directory_cannot_redirect_database(database_path, tmp_path, symlinks_available):
    external = tmp_path / "external"
    external.mkdir()
    (tmp_path / "local-results").symlink_to(external, target_is_directory=True)
    with pytest.raises(AuditStoreError):
        SQLiteAuditStore(database_path)
    assert list(external.iterdir()) == []


def test_existing_symlink_file_is_rejected(database_path, tmp_path, symlinks_available):
    target = tmp_path / "existing.sqlite3"
    target.write_bytes(b"not a database")
    database_path.parent.mkdir(parents=True)
    database_path.symlink_to(target)
    with pytest.raises(AuditStoreError):
        SQLiteAuditStore(database_path)
    assert target.read_bytes() == b"not a database"


def test_unrelated_database_not_repurposed(database_path):
    database_path.parent.mkdir(parents=True)
    with closing(sqlite3.connect(database_path)) as db, db:
        db.execute("CREATE TABLE unrelated (value TEXT)")
        db.execute("INSERT INTO unrelated VALUES (?)", ("keep",))
    original = database_path.read_bytes()
    with pytest.raises(AuditStoreError):
        SQLiteAuditStore(database_path)
    assert database_path.read_bytes() == original


def test_unsupported_schema_version_is_rejected_without_migration(database_path):
    SQLiteAuditStore(database_path)
    with closing(sqlite3.connect(database_path)) as db, db:
        db.execute("PRAGMA user_version = 999")
    original = database_path.read_bytes()
    with pytest.raises(AuditStoreError):
        SQLiteAuditStore(database_path)
    assert database_path.read_bytes() == original


def test_disappeared_database_is_not_silently_recreated(database_path):
    store = SQLiteAuditStore(database_path)
    run = manifest()
    store.create_run(run)
    database_path.unlink()
    with pytest.raises(AuditStoreError):
        store.snapshot(run.run_id)
    assert not database_path.exists()


def test_fully_accounted_run_can_contain_incomplete_trials(database_path):
    store = SQLiteAuditStore(database_path)
    run = manifest(baselines=("robust",), case_count=1, repetitions=3)
    store.create_run(run)
    store.append_observation(observed(run))
    for repetition in (1, 2):
        store.append_observation(TrialObservation(
            key=key(run, repetition_index=repetition), incomplete_reason="execution_exception",
        ))
    snapshot = store.snapshot(run.run_id)
    assert (snapshot.expected_count, snapshot.recorded_count,
            snapshot.incomplete_count, snapshot.missing_count) == (3, 1, 2, 0)


def test_invalid_manifest_copy_is_not_persisted(database_path):
    store = SQLiteAuditStore(database_path)
    run = manifest()
    invalid = run.model_copy(update={"configuration_sha256": "synthetic-private-config"})
    with pytest.raises(AuditStoreError) as caught:
        store.create_run(invalid)
    assert "synthetic-private-config" not in str(caught.value)
    with pytest.raises(AuditStoreError):
        store.snapshot(run.run_id)
    assert b"synthetic-private-config" not in database_path.read_bytes()


def test_snapshot_detects_inconsistent_stored_identity(database_path):
    store = SQLiteAuditStore(database_path)
    run = manifest()
    store.create_run(run)
    store.append_observation(observed(run))
    # Deliberate external modification of this disposable test database.
    with closing(sqlite3.connect(database_path)) as db, db:
        db.execute("UPDATE observations SET trace_id = ?", (str(uuid4()),))
    with pytest.raises(AuditStoreError, match="identity mismatch"):
        store.snapshot(run.run_id)


def test_snapshot_rejects_unknown_stored_fields_without_echo(database_path):
    store = SQLiteAuditStore(database_path)
    run = manifest()
    store.create_run(run)
    item = observed(run)
    store.append_observation(item)
    with closing(sqlite3.connect(database_path)) as db, db:
        payload = item.model_dump_json()[:-1] + ',"prompt":"synthetic-private-marker"}'
        db.execute("UPDATE observations SET observation_json = ?", (payload,))
    with pytest.raises(AuditStoreError) as caught:
        store.snapshot(run.run_id)
    assert "synthetic-private-marker" not in str(caught.value)


def test_rejects_existing_empty_unrecognized_file(database_path):
    database_path.parent.mkdir(parents=True)
    database_path.touch()
    with pytest.raises(AuditStoreError):
        SQLiteAuditStore(database_path)
    assert database_path.read_bytes() == b""


def test_rejects_symlink_sidecar(database_path, tmp_path, symlinks_available):
    store = SQLiteAuditStore(database_path)
    run = manifest()
    store.create_run(run)
    target = tmp_path / "outside-journal"
    target.write_bytes(b"preserve")
    database_path.with_name(database_path.name + "-journal").symlink_to(target)
    with pytest.raises(AuditStoreError):
        store.append_observation(observed(run))
    assert target.read_bytes() == b"preserve"


def test_relative_path_is_anchored_to_repository_working_directory(database_path):
    path = database_path.relative_to(database_path.parents[2])
    assert path.as_posix() == "local-results/measurements/audit.sqlite3"
    store = SQLiteAuditStore(path)
    run = manifest()
    store.create_run(run)
    assert SQLiteAuditStore(database_path).snapshot(run.run_id).manifest == run


def test_same_baseline_and_repetition_in_distinct_cases_are_distinct_slots(database_path):
    store = SQLiteAuditStore(database_path)
    run = manifest()
    store.create_run(run)
    first = observed(run, case_index=0)
    second = observed(run, case_index=1)
    store.append_observation(second)
    store.append_observation(first)
    assert store.snapshot(run.run_id).observations == (first, second)


def test_existing_hard_link_is_rejected(database_path, tmp_path):
    target = tmp_path / "other.sqlite3"
    target.write_bytes(b"preserve")
    database_path.parent.mkdir(parents=True)
    database_path.hardlink_to(target)
    with pytest.raises(AuditStoreError):
        SQLiteAuditStore(database_path)
    assert target.read_bytes() == b"preserve"


def test_schema_identity_is_rechecked_for_existing_store(database_path):
    store = SQLiteAuditStore(database_path)
    run = manifest()
    store.create_run(run)
    with closing(sqlite3.connect(database_path)) as db, db:
        db.execute("PRAGMA application_id = 0")
    with pytest.raises(AuditStoreError):
        store.snapshot(run.run_id)
