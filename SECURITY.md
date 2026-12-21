# Security Policy

## Scope

Tbench RelayBench executes multi-stage coding benchmark tasks and verifier scripts.
- `relaybench handoff init/lint/score` and `relaybench report` are purely static and never execute repository code.
- `relaybench verify --sandbox docker` executes stage solutions, Crucible controls, and read-only graders inside isolated `--network none --cap-drop ALL` containers.
- `--driver cli` invokes your supplied CLI command template on the host; run untrusted agent binaries inside your own VM or container boundary.

## Reporting a Vulnerability

Email **security@tbench.in** (or **support@tbench.in**) with subject `[RelayBench Security Report]`. Do not open public issues for undisclosed security vulnerabilities.
