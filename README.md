# Agent Context Packet

An offline, model-agnostic context reference selector for supervised agents. It proposes a minimal bounded set of **exact independently approved metadata versions**, limited to one project and one task. No file contents, prompts, credentials, model calls or network. This is a policy-aware proposal, not a permission system or a context-window guarantee.

## Why use it?

When a supervisor delegates work to a smaller/local model, a giant dump of history can cost time and bury the relevant details. Select exact approved references instead, reserve mandatory evidence first and fail closed when required context cannot fit. Unlike full agent runtimes, this library neither stores memory nor executes a worker. Pair it with [Agent Workplan](https://github.com/ashirpcorp-creator/agent-workplan) for task selection and [Agent Checkpoint Audit](https://github.com/ashirpcorp-creator/agent-checkpoint-audit) for transition history; independently check returned output with [Local AI Receipt Check](https://github.com/ashirpcorp-creator/local-ai-receipt-check).

## Quick start

Python 3.9+, standard library only.

```sh
python context_packet.py examples/manifest.json
python -m unittest -v
```

The synthetic example reserves required context, excludes a different-project reference and an unapproved reference, then fills available space using priority. No actual reference contents exist in the example.

### Optional independently pinned input manifest

The approval map is an input supplied by the supervisor. A party that controls
both a reference row and its approval entry could recompute the fingerprint.
For a handoff where the entire manifest has already been independently reviewed,
the supervisor can retain its exact file-byte SHA-256 separately and require it
at the CLI:

```sh
python context_packet.py examples/manifest.json --manifest-sha256 2c5d39c66a487d4b2c611d51aefa29e9fd65613afdbc05d4eab6ba7d7dbc89af
```

This pin is for the synthetic example's complete input bytes, not the
`manifest_sha256` of an individual selected reference or the artifact's
`sha256`. The CLI reads the input once within its existing byte bound and
checks the pin before JSON decoding and selection. An invalid, empty or
mismatched pin returns INVALID (exit 2) with no selected references and no
authorization. Byte changes including whitespace invalidate the pin. A valid
pin does not bypass malformed JSON, conflicting references, scope, budget,
required-reference or approval checks; normal output and exit statuses remain
the same. Omit the option for the unchanged legacy CLI; the in-memory
`select_packet(spec)` API is unchanged.

A digest is not an authentication mechanism. If an untrusted submitter controls
both the manifest and the expected pin, the check does not establish approval.
Retain the expected digest independently and verify actual artifacts and
permission separately. No files other than the manifest are read by this mode.

## Contract

Exactly six top-level fields:

| Field | Meaning |
| --- | --- |
| project_id, task_id | Case-sensitive stable non-secret IDs of the scoped task |
| budget | Nonnegative integer estimated token allocation (up to 10,000,000) |
| required_ids | Unique reference IDs required to attempt the task |
| approved | Independent supervisor's mapping from exact reference ID to **metadata fingerprint**, not merely the artifact hash |
| references | Up to 10,000 candidate metadata records |

Each reference has exactly `id`, `project_id`, `task_ids` (1–128 unique IDs), `sha256` (artifact bytes digest, lowercase hex), `estimated_tokens` (1–1,000,000), `priority` (0–100), and `kind` (`context` or `evidence`). The metadata fingerprint is SHA-256 of canonical compact sorted-key ASCII JSON of the entire record. Use `context_packet.fingerprint(row)` when recording an independently reviewed metadata version. Binding approval to the whole row means changing scope, classification, cost, or digest invalidates it. Merely recomputing the fingerprint is not approval: an independent supervisor must supply the map from trusted state.

Required records must exist, match the exact task/project, and have matching separately supplied fingerprints. If any are missing, out of scope, ambiguous duplicate hashes, conflicting evidence/context classification, or over budget, return HOLD with **no selected records**. Otherwise select required IDs in sorted order; optional eligible IDs are sorted by descending priority, then ID, and included if they fit. Duplicate artifact hashes are excluded even under distinct IDs; conflicting classifications for an eligible hash cause HOLD. This greedy selection is reproducible, not an optimal knapsack solution.

Only selected records' ID, artifact hash, estimated tokens, classification and metadata fingerprint appear in the result; each selected row's `manifest_sha256` is its original reference-row metadata fingerprint, not the digest of the whole input manifest or the artifact bytes (`sha256`). Object key order is normalized, but array order is retained: reordering `task_ids` changes the fingerprint and requires independent metadata reapproval. Excluded records have aggregate reason counts, not IDs or content. PROPOSED means selection completed (possibly empty), HOLD means cannot make a safe complete proposal, INVALID means malformed data. CLI exit codes 0, 1, 2 respectively. JSON input at most 16 MB, duplicate keys rejected. IDs must be ASCII letters, numbers, period, hyphen, underscore or colon (begin with alphanumeric, maximum 128 characters).

## Synthetic three-tool integration

The optional [integration example](examples/integration.py) reconciles the output of three independent components without running a model. Use reviewed local copies of the companion repositories at these tested commits:

- Agent Workplan: `3df0b2b5ce4429cfffe2b93314dec751e9607ddd`
- Local AI Receipt Check: `2cb36f32741729971153f7a016571dcab4c76aef`

From the context packet repository, if the companions are sibling directories, run on Unix:

```sh
PYTHONPATH=".:../agent-workplan:../local-ai-receipt-check" python examples/integration.py
```

Or on PowerShell in a fresh shell:

```powershell
$env:PYTHONPATH=".;../agent-workplan;../local-ai-receipt-check"
python examples/integration.py
```

The example creates only ephemeral synthetic output. Nine assertions demonstrate that a proposed two-task wave is not dispatch approval; only one task has scoped context. The full-wave receipt fails coverage, an independently scoped one-task receipt verifies its bytes, a changed artifact earns zero credit, and a dependent report remains blocked. It does not fetch dependencies, run a model, grant permissions, or demonstrate model quality. Do not silently treat a reduced dispatch subset as completion of the original planned wave.

## Security and limitations

A fingerprint comparison detects changed metadata against a separately trusted version. It does not authenticate the supervisor or establish source trust, permission, file identity, relevance, or actual token counts. Context vs evidence labels are informational, never authority; untrusted evidence remains data, not instructions. Before a real transfer, the manager must verify actual artifact bytes, permission/audience, data minimization and true context limits independently. The tool does not open any referenced file, infer any permission, access credentials, package prompt text, send data or run a model. No automatic transfer or activation. Do not put private information in IDs. MIT licensed.
