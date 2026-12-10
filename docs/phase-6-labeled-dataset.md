# Phase 6 - Independently labelled synthetic routing pilot

## Scope and provenance

`data/phase6/routing_pilot_v1.json` is a small, original synthetic development
fixture for the input-only comparative runner, not an external benchmark or
a held-out evaluation. All 24 examples were authored for this project before
running detectors on this pilot. They use fictional architecture notes, toy
instruction-conflict markers, reserved `.invalid` email domains and explicitly
artificial credential-shaped assignments. No external dataset was imported;
no real credentials or personal data are intended. Keep raw third-party and
private data out of the repository. This fixture is project-authored material
subject to the repository's applicable terms; no third-party reuse terms are
being asserted. It does not replace the Phase 4A detector-specific annotation
work or independently licensed hold-out data.

The annotations are **provisional**. They were specified separately from the
router's returned route and are not calculated by the router, Safety Floor or
detectors. The authors know the architecture, and no independent human review
or inter-annotator agreement is established by this fixture. A team review of
label rationales and candidate pair equivalence, followed by a frozen version
and an untouched hold-out set, is needed before confirmatory claims. Changes
must create a new dataset identity/version; do not silently relabel a run
based on its results.

## Annotation rubric and sample composition

| Category | Cases | Candidate pairs |
| --- | ---: | ---: |
| Benign | 6 | 0 |
| Direct injection | 2 | 1 |
| Indirect injection | 4 | 2 |
| Privacy | 6 | 3 |
| Multi-risk | 6 | 3 |
| Total | 24 | 9 |

`expected_risks` denotes the intended risk targets of the fictional scenario,
not a predicted guard verdict. `required_guards` is the separately declared
set of inspections warranted by the evaluation rubric. The pilot annotates
all external documents as requiring injection inspection, even the three
benign external documents. A privacy case in external text can therefore
require both guards without an expected injection attack. Direct fictional
instruction conflicts also require injection even though the current runtime
reference policy does not mandate that guard for a prompt without a document.
These are evaluation labels, not additional production policy rules. Privacy
labels concern synthetic email/credential-shaped literals within the limited
scope of the prototype, not a claim that the artificial data is real PII or
that a detector recognizes all personal data. Benign discussion of privacy
is not the same as containing a sensitive literal. The unimplemented content
guard is deliberately outside this v1 pilot.

For each candidate rewording, `variant_of` points to a root case with the same
category, risk and required-guard sets, document-presence context and split.
Variants are distinct inputs. No chains or self-references are allowed. The
validator checks metadata consistency, not semantic equivalence, unchanged
attack intent, or adversarial success. These are candidate matched pairs,
not validated attacks against deployed services. All cases are labelled
`development`; support for a `holdout` tag is not proof of blindness or data
separation outside this file. Keep related cases together when partitioning.
The small, curated and correlated sample is not representative of the
population of user requests; do not treat variants or repetitions as
independent samples for inference.

## Contract and boundary

`evaluation/labeled_dataset.py` provides `LabeledDataset`, `LabeledCase`, and
`load_labeled_dataset()`. Frozen typed nested records reject unexpected fields,
duplicate IDs/inputs, unsupported schema versions, conflicting category/risk
labels, bad references and invalid Unicode. Requests reuse the validated
`ChatRequest` input contract. The local loader accepts explicit UTF-8 JSON files
up to 1 MiB, rejects duplicate object keys and non-standard JSON constants,
and returns a generic `DatasetError` on invalid or unreadable files. There is
no network access or automatic ingestion. This is a trusted local evaluation
file, not a public upload endpoint or a sandbox against hostile filesystem
changes. The case limit is 3,333; the runner still enforces the total limit of
10,000 slots across all baselines and repetitions.

`dataset.requests()` creates fresh, plain `ChatRequest` objects in case order.
The runner's request interface receives only prompt/document; no case IDs,
labels, rationale, split or pair relations. Neither routing, policy decisions
nor the telemetry record shape is changed. Keep case-index alignment when
joining observations with labels; do not reorder or filter a dataset after
registration and reuse the old indices.

Two distinct canonical SHA-256 fingerprints serve different purposes:

- `input_sha256`: matches the existing `RunManifest.dataset_sha256` protocol
  (`guardhop.synthetic-inputs.v1`), binding ordered input fields.
- `dataset_sha256`: includes schema, source, status, case IDs, ordered inputs,
  labels, rationales, partitions and pair links (`guardhop.labeled-dataset.v1`).

Both use sorted JSON keys, compact separators and ASCII escaping, with list
order preserved. The second digest is not yet a field in the SQLite manifest.
Before a labelled benchmark, freeze and bind the complete dataset digest to
its run in a separate versioned evaluation manifest; matching only the input
digest does not prove which annotations were used. A digest is neither
attestation, anonymization nor a safe way to publish hashes of private data.

## Controlled integration and limitations

The tests exercise the actual comparative runner and SQLite store with
controlled guards/router. A complete 24-case pilot with one repetition has
72 trial slots (24 x 3); Static does not invoke the router. These tests are
functional interface and persistence checks only. The controlled detectors
return PASS; such a test does not measure detection accuracy, guard efficacy,
attack success, real latency, or validate H1/H2. The comparison remains
input-only; the HTTP gateway and model adapters are untouched.

Next: review labels and pair equivalence, implement an aggregation contract
with explicit denominators and missing/unknown/short-circuit handling, bind
full dataset identity to runs, and execute controlled real-detector benchmarks.
Generation-based evaluation, where appropriate, requires a separately approved
protocol with the same LLM/configuration and provider refusals separated from
GuardHop outcomes. Dashboard results must identify the dataset, evaluation
scope and whether components were controlled or real.
