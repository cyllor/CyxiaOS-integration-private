# CyxiaOS integration private queue

This repository is private. It stores candidate patches, evidence and authorization records for the single CyxiaOS integration coordinator. Do not copy private design packages, credentials or evidence to the public CyxiaOS repository.

## Queue branch protocol

Each specialist may create only a unique `candidate/<task-id>/<package-id>` branch from the current `main` and put its complete, immutable candidate files there. It must return the exact branch and commit SHA. Another specialist must never alter that branch. The main coordinator reads the private ref and verifies every byte and digest, then records processing separately. Git branch presence is durable discovery, not authorization or a FIFO guarantee; no participant may delete a candidate before the coordinator has recorded a verified terminal result. The 15 task prompts have been updated to use this private handoff and preserve their original public-repository write prohibition.

## Layout

- `candidates/<package-id>/manifest.json`: one immutable package identity and exact source, patch and evidence digests.
- `candidates/<package-id>/patch.diff` and `evidence/<package-id>/...`: full candidate bytes and original logs, not a summary or truncated response.
- `authorizations/<request-id>.json`: a proposal binding one package, exact reviewed tree, target, expected head and applicable checks to a GitHub PR review.
- `transactions/<request-id>/<sequence>.json`: append-only state events. States are queued, validated, authorized, writing, committed, blocked or rejected.

Schemas in `schema/` define the minimum fields. A file's presence is not authorization. The writer must fetch and validate the GitHub review and CI/check-run identities directly, confirm the reviewer differs from the author, verify actual bytes and hashes, and re-read the target ref before and after a non-force operation. Reject stale or mismatched evidence. No automatic promotion of UNKNOWN results.

## Trust boundary and activation

The existing ChatGPT Codex Connector currently has all-repository read/write access, including this repository. Therefore files here can be candidate inputs, but are not trusted approvals by themselves. The trust anchor for an authorization is a current GitHub review on the exact private proposal PR, independently verified by the writer against GitHub's API and the exact commit/tree/checks. An authorization record without that review is inert.

Only the main integration task may request production writes. The writer GitHub App is limited to the CyxiaOS and this private repository, with Contents and Pull requests read/write and Actions and Checks read-only. It must not have Administration, Secrets, Workflows or ruleset bypass. Both protected CyxiaOS branches require PR and independent review; the V0.30 target additionally requires the existing ARM, x86 and local-network checks.

GitHub currently states that rulesets are not enforced on this personal-account private repository without moving to a Team organization. Its Git history and files are therefore not a server-enforced authorization boundary. Review records must be checked live against GitHub, and production use remains blocked until an enforceable authorization boundary exists.\n\nThis repository is provisioned as storage only. Production consumption stays disabled until the App is installed and its key placed in a protected Actions secret by the owner, a separate reviewer is available, the GitHub review is independently verified and the private authorization path has enforceable protection, the writer workflow is integrated from a trusted protected ref, and the concurrent/stale/crash/recovery tests pass. A mutable file, timestamp, workflow concurrency group or expected_sha alone is not a distributed lock.

## Candidate manifest version 2 — published V0.30.3 design (2026-12-06)

The current production development / L1 target is `work/v0302-unified-cpu-refactor`. The published design identity for explicitly rebound packages is `82081bf009310850100be8c6bddaa1b64631dc67`. See public PR #268 and the actual merged `docs/implementation/v0301-parallel-work.json` for the R157 CPU package binding. This section does not issue a new assignment.

- Preserve `schema/candidate-v1.json` and historical manifests byte-for-byte. Select the schema by the actual manifest `schema_version`; no version fallback or rewriting a historical design identity.
- New candidates explicitly assigned to the above published design and L1 branch use `schema/candidate-v2.json` with `schema_version: 2`. A structural match is not a grant, approval, freeze, or verdict. The coordinator must independently compare the exact merged package/task, source base and tree, design identity, file/object allowlist, dependencies, current compatible preimages and candidate bytes with the live public dispatch ledger. Incomplete, stale, conflicting or unassigned packages remain held. Preserve task/run, exact head/tree, patch and evidence lengths/digests, original commands/logs and remaining proof in the immutable package.
- V2 rejects the pending Linux-compatibility source, alternate unapproved design identities, L2 and historical branch targets. It does not authorize new ABI or Proposed capabilities. NOT_RUN has null exit_code; UNKNOWN may have null if the actual exit code is unavailable. Keep actual exit codes and evidence classes, never manufacture a success.
- Run `python schema/test_candidate_v2.py` with jsonschema Draft 2020-12 to reproduce the structural fixtures. Fixture acceptance is not product or package acceptance.
- The separate Writer App, server Restrict updates, extra trusted authorization path, special concurrency coordination and independent Reviewer App/daily manual approval described in the historical workflow sections above were cancelled by the user. Current integration uses the existing authorized connector and standard PR/CI, actual server rules, exact live ledger checks and serial main-coordinator writes. No new access-control, authorization or transaction record is created by this migration; product-kernel authority, fencing, stop evidence, and formal acceptance requirements remain unchanged.
