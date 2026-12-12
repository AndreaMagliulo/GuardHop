# File guide

This guide describes every tracked file in the academic code package. Earlier regression tests and opt-in research utilities are retained because they support the project's validation. The historical documentation and CI files remain in the full repository at commit `f38f88ab96bca84b60cd3d193a915e5879219a5b`.

## Project files

- `.dockerignore`: Excludes local evidence, secrets, caches and development files from the Docker build context.
- `.env.example`: Documents optional server-side provider configuration without storing credentials.
- `.gitignore`: Keeps local environments, caches, private data and measurement outputs out of Git.
- `Dockerfile`: Builds the Python gateway image and runs it as a non-root user.
- `FILES.md`: Lists the purpose of each file in the academic code package.
- `README.md`: Explains the project, installation, experimental results and limits.
- `compose.demo.yaml`: Starts the historical console on port 8001 with read-only evidence mounts and a snapshot healthcheck.
- `compose.yaml`: Starts the default simulation gateway on the local port 8000.
- `pyproject.toml`: Defines package metadata, Python dependencies, optional extras, packaged resources and test configuration.

## Synthetic data

- `data/phase6/reviewed_extension_v1_review.json`: Records the frozen cohort review, configuration decisions and source pins. Its document references belong to the full repository commit.
- `data/phase6/routing_pilot_v1.json`: Contains the earlier 24-case synthetic routing pilot and provisional labels.
- `data/phase6/routing_reviewed_extension_v1.json`: Contains the 43 reviewed synthetic evaluation cases, risk labels and required inspection sets.

## Application source

- `src/guardhop/__init__.py`: Defines the GuardHop package.
- `src/guardhop/api.py`: Keeps the previous API import compatible by exposing the current FastAPI application.
- `src/guardhop/contracts.py`: Re-exports the canonical security contracts for older imports.
- `src/guardhop/core/__init__.py`: Defines the core package for models and orchestration.
- `src/guardhop/core/models.py`: Defines request, route, guard and policy data contracts and interfaces.
- `src/guardhop/core/pipeline.py`: Coordinates router, policy, selected input checks, optional generation and output validation.
- `src/guardhop/core/privacy_patterns.py`: Defines shared patterns for email addresses and credential assignments.
- `src/guardhop/core/trusted_boundary.py`: Builds server-derived document-presence context from validated request fields.
- `src/guardhop/evaluation/__init__.py`: Defines the evaluation and telemetry package.
- `src/guardhop/evaluation/benchmark.py`: Runs local protected or input-only comparative experiments and stores their observations.
- `src/guardhop/evaluation/capture.py`: Measures and captures a single guarded pipeline invocation.
- `src/guardhop/evaluation/compare_wolf_variants.py`: Compares saved FP32 and quantized Wolf probe reports without rerunning inference.
- `src/guardhop/evaluation/comparison.py`: Defines typed input-only comparison records and captures baseline preflight outcomes.
- `src/guardhop/evaluation/console/index.html`: Provides the HTML shell of the historical console.
- `src/guardhop/evaluation/console/styles.css`: Styles the console, charts, controls and responsive layouts.
- `src/guardhop/evaluation/console_view.py`: Renders validated historical data as escaped HTML for the four console views.
- `src/guardhop/evaluation/dashboard.py`: Builds the metadata-only dashboard projection from bound evaluation reports.
- `src/guardhop/evaluation/dashboard_api.py`: Serves the local read-only historical API and console for an operator-selected run.
- `src/guardhop/evaluation/dataset_prep.py`: Prepares the optional train-only injection pilot in an ignored local directory.
- `src/guardhop/evaluation/experiment.py`: Defines run identities, dataset bindings, trial keys and observations.
- `src/guardhop/evaluation/final_evidence.py`: Checks exact evidence byte pins and exposes the verified OFF/ON resource pair.
- `src/guardhop/evaluation/inspector.py`: Builds the historical case catalog and per-trial comparison details.
- `src/guardhop/evaluation/label_review.py`: Generates deterministic blind annotation sheets for local review of synthetic or pilot cases.
- `src/guardhop/evaluation/labeled_dataset.py`: Validates labeled synthetic datasets and computes input and label digests.
- `src/guardhop/evaluation/logger.py`: Stores typed experiment metadata in SQLite and reads closed historical snapshots.
- `src/guardhop/evaluation/metrics.py`: Calculates descriptive, detector and paired-case metrics with explicit denominators.
- `src/guardhop/evaluation/phase4b_runtime_limits.py`: Checks optional real tokenizer coverage and worker deadline boundaries.
- `src/guardhop/evaluation/phase4b_runtime_smoke.py`: Runs an explicitly enabled real Wolf integration smoke on synthetic inputs.
- `src/guardhop/evaluation/phase5_http_chat_ollama_smoke.py`: Runs a local HTTP smoke through real Wolf and Ollama with synthetic cases.
- `src/guardhop/evaluation/phase5_http_real_smoke.py`: Checks the HTTP preflight path with real isolated Wolf and no generation.
- `src/guardhop/evaluation/resource_monitor.py`: Samples CPU and RSS for explicitly identified processes in bounded measurement windows.
- `src/guardhop/evaluation/resource_wolf_probe.py`: Runs a bounded resource-monitoring probe around the optional Wolf experiment.
- `src/guardhop/evaluation/strategies.py`: Implements the Strategy interface and Static, Naive and Robust input-only selections.
- `src/guardhop/evaluation/trace.py`: Projects guarded pipeline outcomes into structured metadata without raw text.
- `src/guardhop/evaluation/wolf_probe.py`: Runs the opt-in pinned Wolf ONNX CPU probe on local train-only pilot inputs.
- `src/guardhop/guards/__init__.py`: Defines the input security-check package.
- `src/guardhop/guards/executor.py`: Executes approved guards in order and records attempts, outcomes and early blocks.
- `src/guardhop/guards/isolated_wolf.py`: Implements the process-isolation Proxy for Wolf inference, including timeout and worker cleanup.
- `src/guardhop/guards/privacy.py`: Implements limited pattern-based input privacy checks.
- `src/guardhop/guards/prototype.py`: Assembles the real injection and privacy guards in the executor registry.
- `src/guardhop/guards/wolf.py`: Implements the Wolf ONNX scorer and maps injection scores to guard verdicts.
- `src/guardhop/llm/__init__.py`: Defines the provider adapter package.
- `src/guardhop/llm/client.py`: Defines the common generation interface and structured provider failure types.
- `src/guardhop/llm/gemini.py`: Adapts the optional Gemini Developer API to the common LLM interface.
- `src/guardhop/llm/ollama.py`: Adapts the local Ollama HTTP API to the common LLM interface.
- `src/guardhop/main.py`: Defines the FastAPI endpoints, runtime lifecycle and sanitized HTTP outcomes.
- `src/guardhop/models.py`: Re-exports the canonical simulation models for compatibility.
- `src/guardhop/output_check/__init__.py`: Defines the output-validation package.
- `src/guardhop/output_check/checker.py`: Checks candidate output for invalid length, blank text and configured privacy patterns.
- `src/guardhop/policy.py`: Re-exports the simulation policy function for earlier callers.
- `src/guardhop/router/__init__.py`: Exposes the router interface and compatibility helpers.
- `src/guardhop/router/risk_profiler.py`: Extracts deterministic multi-label routing hints from prompts and documents.
- `src/guardhop/router/security_router.py`: Converts heuristic risk signals into advisory guard proposals.
- `src/guardhop/runtime.py`: Assembles the optional protected runtime, selects one provider and owns the Wolf worker lifecycle.
- `src/guardhop/safety_floor/__init__.py`: Defines the independent policy package.
- `src/guardhop/safety_floor/config.py`: Loads and validates the versioned server-side YAML security policy.
- `src/guardhop/safety_floor/engine.py`: Implements the three routing modes for the simulation endpoint without executing guards.
- `src/guardhop/safety_floor/route_validator.py`: Adds required guards to a proposed simulation route.
- `src/guardhop/safety_floor/runtime_policy.py`: Combines advisory proposals with mandatory rules and blocks unavailable selections.
- `src/guardhop/safety_floor/security_policies.yaml`: Defines the version-one mandatory injection check for requests containing an external document.

## Automated tests

- `tests/test_chat_mock.py`: Verifies default mock chat, validation and the absence of real guard or model execution.
- `tests/test_compare_wolf_variants.py`: Checks offline comparison of compatible and incompatible Wolf probe reports.
- `tests/test_contracts.py`: Checks shared route, guard and policy contract validation.
- `tests/test_fase2_routing_l.py`: Preserves the Phase 2 baseline comparison and API validation behavior.
- `tests/test_guarded_pipeline.py`: Checks fail-closed orchestration and mandatory guard execution with controlled components.
- `tests/test_isolated_wolf.py`: Checks worker startup, timeout, invalid responses and cleanup without downloading a model.
- `tests/test_label_review.py`: Checks deterministic blind review preparation and safe local destinations.
- `tests/test_layout.py`: Checks compatibility imports and routing behavior after the layout migration.
- `tests/test_phase3_pipeline_integration.py`: Checks the heuristic router with the guarded pipeline and test doubles.
- `tests/test_phase4_dataset_prep.py`: Checks balanced train-only pilot preparation and validation offline.
- `tests/test_phase4b_runtime_limits.py`: Checks tokenizer coverage and deadline-probe contracts using controlled inputs.
- `tests/test_phase4b_runtime_smoke.py`: Checks the optional real-guard smoke entry point with an injected scorer.
- `tests/test_phase5_gemini_client.py`: Checks Gemini request, response and failure handling with mocked HTTP.
- `tests/test_phase5_http_chat_ollama_smoke.py`: Checks the real-chat smoke command and report destination without running models.
- `tests/test_phase5_http_operational_failures.py`: Checks HTTP preflight handling of router, policy and guard failures.
- `tests/test_phase5_http_preflight.py`: Checks the configured and unconfigured preflight HTTP boundary.
- `tests/test_phase5_http_real_guards.py`: Checks HTTP integration using real guard adapters and controlled scoring.
- `tests/test_phase5_http_real_smoke.py`: Checks the optional HTTP preflight smoke contract and sanitized report.
- `tests/test_phase5_managed_runtime.py`: Checks provider configuration, model identity and managed-runtime lifecycle offline.
- `tests/test_phase5_ollama_client.py`: Checks the Ollama HTTP adapter with controlled transport responses.
- `tests/test_phase5_output_pipeline.py`: Checks that missing or failed output validation prevents response release.
- `tests/test_phase5_pattern_output_checker.py`: Checks the limited privacy and output validity rules.
- `tests/test_phase5_privacy_pattern_regression.py`: Preserves the shared privacy pattern behavior and regression guarantees.
- `tests/test_phase5_protected_chat.py`: Checks protected HTTP chat, sanitized failures and approved output release.
- `tests/test_phase5_provider_outcomes.py`: Checks structured provider refusals, malformed responses and input limits.
- `tests/test_phase5_trusted_boundary.py`: Checks server-derived context and rejection of client-supplied trust metadata.
- `tests/test_phase6_audit_record.py`: Checks metadata-only guarded outcome records and correct reason categories.
- `tests/test_phase6_audit_store.py`: Checks SQLite persistence, uniqueness, snapshot completeness and storage constraints.
- `tests/test_phase6_comparative_runner.py`: Checks baseline scheduling, recorded execution and error accounting.
- `tests/test_phase6_dashboard_api.py`: Checks local historical HTTP source binding and access restrictions.
- `tests/test_phase6_dashboard_console.py`: Checks server-rendered console views, headers and explicit asset routes.
- `tests/test_phase6_dashboard_read_model.py`: Checks historical metrics projection against controlled observations.
- `tests/test_phase6_dataset_binding.py`: Checks matching dataset identity and rejects input or label drift.
- `tests/test_phase6_detector_metrics.py`: Checks detector confusion counts and coverage using hand-counted examples.
- `tests/test_phase6_experiment_runner.py`: Checks trial identities, protected-run scheduling and typed persisted observations.
- `tests/test_phase6_labeled_dataset.py`: Checks synthetic dataset contracts, digests and case projection.
- `tests/test_phase6_metrics.py`: Checks latency, workload, omissions and their denominators using expected values.
- `tests/test_phase6_pair_metrics.py`: Checks matched-case comparisons and distinguishes missing observations from outcomes.
- `tests/test_phase6_pipeline_inspector.py`: Checks metadata-only per-case drill-down and guard execution states.
- `tests/test_phase6_resource_monitor.py`: Checks resource windows, process identity and incomplete sampling.
- `tests/test_phase6_strategy_preflight.py`: Checks distinct input-only strategy selections and actual guard execution.
- `tests/test_phase6_timed_capture.py`: Checks timing and metadata capture without changing pipeline results.
- `tests/test_phase7_dashboard_dataset_binding.py`: Checks selection of the correct frozen dataset without fallback.
- `tests/test_phase7_demo_navigation.py`: Checks native navigation and focus destinations in the guided replay.
- `tests/test_phase7_docker_demo.py`: Checks Compose, loopback, read-only mounts and Docker configuration invariants.
- `tests/test_phase7_guided_demo.py`: Checks deterministic recorded scenarios and the five-step historical replay.
- `tests/test_phase7_performance_evidence.py`: Checks exact evidence binding, separate OFF/ON presentation and missing-data behavior.
- `tests/test_policy_config.py`: Checks versioned YAML configuration and invalid-policy rejection.
- `tests/test_real_guards.py`: Checks Wolf and privacy guard contracts, failures and boundaries with controlled scorers.
- `tests/test_resource_wolf_probe.py`: Checks optional resource probe arguments and resource preflight limits.
- `tests/test_risk_profiler.py`: Checks deterministic risk hints and field provenance.
- `tests/test_runtime_policy.py`: Checks mandatory policy enforcement and unavailable-guard blocking.
- `tests/test_security_router.py`: Checks advisory proposals, compatibility and independent policy authority.
- `tests/test_simulation.py`: Checks health, routing modes and the absence of real execution in the simulator.
- `tests/test_wolf_probe.py`: Checks pinned local probe input validation and score handling without downloading weights.
