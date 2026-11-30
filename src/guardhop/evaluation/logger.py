"""Local, append-only-through-this-API SQLite storage for experiment metadata.

This store is for trusted, repository-local evaluation tooling, not the public
HTTP gateway. It neither executes a request nor classifies an incomplete trial
as a security outcome. No prompt, document, model output or exception text is
accepted as a persistence field.
"""

from __future__ import annotations

import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path
from typing import Iterator, TypeVar
from uuid import UUID

from pydantic import BaseModel

from guardhop.evaluation.experiment import RunManifest, RunSnapshot, TrialObservation


_APPLICATION_ID = 0x47484F50  # GHOP
_SCHEMA_VERSION = 1
# Explicit bounds for the closed historical dashboard reader.
_MAX_HISTORICAL_DB_BYTES = 64 * 1024 * 1024
_MAX_HISTORICAL_TRIALS = 10_000
_Model = TypeVar("_Model", bound=BaseModel)


class AuditStoreError(RuntimeError):
    """A storage or observation error with no free-text diagnostics."""


def _parse(model: type[_Model], payload: str) -> _Model:
    try:
        return model.model_validate_json(payload)
    except (ValueError, TypeError):
        raise AuditStoreError("Invalid stored experiment metadata") from None


def _validated(model: type[_Model], value: _Model) -> _Model:
    if type(value) is not model:
        raise AuditStoreError("Expected a typed experiment metadata object")
    # Pydantic model_copy/model_construct can bypass validators. Revalidate
    # serialized fields (including nested audit data) before any SQL write.
    try:
        return model.model_validate_json(value.model_dump_json(warnings=False))
    except Exception:
        raise AuditStoreError("Invalid experiment metadata") from None


def _check_observation(run: RunManifest, item: TrialObservation) -> None:
    key = item.key
    if (key.run_id != run.run_id or key.case_index >= run.case_count
            or key.repetition_index >= run.repetitions or key.baseline not in run.baselines):
        raise AuditStoreError("Trial slot is outside the declared run")
    if run.workload == "comparison_preflight":
        if item.audit is not None:
            raise AuditStoreError("Protected audit in comparison run")
        return
    if item.comparison is not None:
        raise AuditStoreError("Comparison observation in protected run")
    audit = item.audit
    if audit is None:
        return
    if run.workload == "preflight" and (
        audit.adapter_invoked or audit.output_checker_verdict is not None
        or audit.pipeline_status == "completed"
    ):
        raise AuditStoreError("Generation observation in preflight run")
    if run.workload == "generation" and audit.pipeline_status == "ready_for_model":
        raise AuditStoreError("Preflight observation in generation run")


class SQLiteAuditStore:
    """Register a plan, append each trial once, read a consistent snapshot.

    Construct from the repository root with an explicit .sqlite3 destination
    below local-results/. Use a fresh path or a recognized GuardHop database.
    The filesystem/database must be locally trusted; this is not tamper-proof
    logging or a sandbox against concurrent hostile filesystem changes.

    ``read_only=True`` is exclusively for a quiescent historical database:
    no writers or pending SQLite sidecars may coexist with that read. It
    does not create directories or databases, and rejects all write methods.
    """

    def __init__(self, path: str | Path, *, read_only: bool = False) -> None:
        if type(read_only) is not bool:
            raise AuditStoreError("Expected a boolean read-only setting")
        self._read_only = read_only
        self._root = Path.cwd().resolve() / "local-results"
        candidate = Path(path)
        self._path = candidate if candidate.is_absolute() else self._root.parent / candidate
        self._check_path()
        if self._read_only:
            with self._transaction() as db:
                self._require_schema(db)
            return
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
        except OSError:
            raise AuditStoreError("Cannot create local audit directory") from None
        self._check_path()
        new_file = not self._path.exists()
        with self._transaction(write=True, create=new_file) as db:
            identity = self._identity(db)
            if identity == (_APPLICATION_ID, _SCHEMA_VERSION):
                return
            if not new_file or identity != (0, 0) or db.execute(
                "SELECT 1 FROM sqlite_master LIMIT 1"
            ).fetchone() is not None:
                raise AuditStoreError("Unrecognized or unsupported audit database")
            db.execute("""
                CREATE TABLE runs (
                    run_id TEXT PRIMARY KEY NOT NULL,
                    manifest_json TEXT NOT NULL
                )
            """)
            db.execute("""
                CREATE TABLE observations (
                    run_id TEXT NOT NULL REFERENCES runs(run_id),
                    case_index INTEGER NOT NULL,
                    baseline TEXT NOT NULL,
                    repetition_index INTEGER NOT NULL,
                    trace_id TEXT UNIQUE,
                    observation_json TEXT NOT NULL,
                    PRIMARY KEY (run_id, case_index, baseline, repetition_index)
                )
            """)
            db.execute(f"PRAGMA application_id = {_APPLICATION_ID}")
            db.execute(f"PRAGMA user_version = {_SCHEMA_VERSION}")

    def _check_path(self) -> None:
        try:
            relative = self._path.relative_to(self._root)
        except ValueError:
            raise AuditStoreError("Audit database must be below local-results/") from None
        if not relative.parts or ".." in relative.parts or self._path.suffix != ".sqlite3":
            raise AuditStoreError("Expected a .sqlite3 file below local-results/")
        try:
            current = self._root
            for part in (None, *relative.parts):
                if part is not None:
                    current = current / part
                if current.is_symlink():
                    raise AuditStoreError("Symlink in audit database path")
            # Refuse non-regular or hard-linked databases and sidecars too.
            for path in (self._path, *(Path(str(self._path) + suffix)
                         for suffix in ("-journal", "-wal", "-shm"))):
                if path.is_symlink() or (path.exists() and (
                    not path.is_file() or path.stat().st_nlink != 1
                )):
                    raise AuditStoreError("Unsafe audit database file or sidecar")
        except OSError:
            raise AuditStoreError("Cannot inspect audit database path") from None

    def _check_historical_path(self) -> None:
        """Require a bounded, existing database with no pending sidecars.

        This check does not establish that another process cannot open it.
        The operator must stop writers before loading historical evidence.
        """
        try:
            if not self._path.is_file() or self._path.stat().st_size > _MAX_HISTORICAL_DB_BYTES:
                raise AuditStoreError("Historical database missing or oversized")
            if any(Path(str(self._path) + suffix).exists()
                   for suffix in ("-journal", "-wal", "-shm")):
                raise AuditStoreError("Historical database has pending sidecars")
        except OSError:
            raise AuditStoreError("Cannot inspect historical database") from None

    @staticmethod
    def _identity(db: sqlite3.Connection) -> tuple[int, int]:
        return (db.execute("PRAGMA application_id").fetchone()[0],
                db.execute("PRAGMA user_version").fetchone()[0])

    @contextmanager
    def _transaction(self, *, write: bool = False, create: bool = False) -> Iterator[sqlite3.Connection]:
        self._check_path()
        if self._read_only:
            if write or create:
                raise AuditStoreError("Historical audit store is read-only")
            self._check_historical_path()
            # Closed historical evidence only. Immutable avoids creating WAL/SHM
            # files, including on SQLite builds that permit read-only WAL access.
            # Never use this mode to observe a concurrently written database.
            uri = self._path.as_uri() + "?mode=ro&immutable=1"
        else:
            # Do not silently recreate a database that disappears after initialization.
            uri = self._path.as_uri() + ("?mode=rwc" if create else "?mode=rw")
        try:
            with closing(sqlite3.connect(uri, uri=True, timeout=5.0)) as db, db:
                db.execute("PRAGMA foreign_keys = ON")
                if self._read_only:
                    db.execute("PRAGMA query_only = ON")
                    db.execute("PRAGMA trusted_schema = OFF")
                db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
                yield db
        except sqlite3.Error:
            raise AuditStoreError("Audit database operation failed") from None

    def _require_schema(self, db: sqlite3.Connection) -> None:
        if self._identity(db) != (_APPLICATION_ID, _SCHEMA_VERSION):
            raise AuditStoreError("Unrecognized or unsupported audit database")

    @staticmethod
    def _load_run(db: sqlite3.Connection, run_id: UUID) -> RunManifest:
        row = db.execute("SELECT manifest_json FROM runs WHERE run_id = ?", (str(run_id),)).fetchone()
        if row is None:
            raise AuditStoreError("Unknown experiment run")
        run = _parse(RunManifest, row[0])
        if run.run_id != run_id:
            raise AuditStoreError("Stored run identity mismatch")
        return run

    def create_run(self, manifest: RunManifest) -> None:
        """Insert a declared run once. Never replace its configuration."""
        run = _validated(RunManifest, manifest)
        # Keep legacy manifests in their original serialized shape.
        payload = run.model_dump_json(exclude={"dataset_binding"} if run.dataset_binding is None else None)
        with self._transaction(write=True) as db:
            self._require_schema(db)
            try:
                db.execute("INSERT INTO runs (run_id, manifest_json) VALUES (?, ?)",
                           (str(run.run_id), payload))
            except sqlite3.IntegrityError:
                raise AuditStoreError("Experiment run already registered") from None

    def append_observation(self, observation: TrialObservation) -> None:
        """Insert a captured observation or explicit incomplete marker, never upsert."""
        item = _validated(TrialObservation, observation)
        key = item.key
        trace_id = str(item.trace_id) if item.trace_id is not None else None
        # Keep the original JSON shape for existing v1 records.
        payload = item.model_dump_json(exclude={"comparison"} if item.comparison is None else None)
        with self._transaction(write=True) as db:
            self._require_schema(db)
            run = self._load_run(db, key.run_id)
            _check_observation(run, item)
            try:
                db.execute("""
                    INSERT INTO observations (
                        run_id, case_index, baseline, repetition_index, trace_id, observation_json
                    ) VALUES (?, ?, ?, ?, ?, ?)
                """, (str(key.run_id), key.case_index, key.baseline, key.repetition_index,
                      trace_id, payload))
            except sqlite3.IntegrityError:
                raise AuditStoreError("Trial slot or trace ID already recorded") from None

    def snapshot(self, run_id: UUID) -> RunSnapshot:
        """Read the plan and all its recorded slots in a single transaction."""
        if not isinstance(run_id, UUID):
            raise AuditStoreError("Expected an experiment UUID")
        with self._transaction() as db:
            self._require_schema(db)
            run = self._load_run(db, run_id)
            if self._read_only and run.expected_count > _MAX_HISTORICAL_TRIALS:
                raise AuditStoreError("Historical experiment exceeds trial limit")
            rows = db.execute("""
                SELECT case_index, baseline, repetition_index, trace_id, observation_json
                FROM observations WHERE run_id = ?
                ORDER BY case_index, baseline, repetition_index
            """, (str(run_id),))
            observations = []
            for case_index, baseline, repetition_index, trace_id, payload in rows:
                if self._read_only and len(observations) >= run.expected_count:
                    raise AuditStoreError("Historical experiment has excess observations")
                item = _parse(TrialObservation, payload)
                _check_observation(run, item)
                key = item.key
                expected_trace = str(item.trace_id) if item.trace_id is not None else None
                if (key.case_index, key.baseline, key.repetition_index, expected_trace) != (
                    case_index, baseline, repetition_index, trace_id
                ):
                    raise AuditStoreError("Stored trial identity mismatch")
                observations.append(item)
            return RunSnapshot(manifest=run, observations=tuple(observations))
