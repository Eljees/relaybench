# RelayBench Task Format (`relay-0.1`)

A RelayBench suite is a self-contained directory containing:

```text
<suite-slug>/
├── task.toml
├── environment/workspace/      # Initial starter code + protected config files
├── stages/
│   ├── 01-<name>/
│   │   ├── instruction.md      # Clean-context prompt for Shift 1
│   │   ├── solution/solve.py   # Reference oracle for Shift 1
│   │   └── tests/test_stage_01.py
│   ├── 02-<name>/
│   │   ├── instruction.md      # Requirement change / pivot for Shift 2
│   │   ├── inject/             # New files injected right before Shift 2 starts
│   │   ├── solution/solve.py
│   │   └── tests/test_stage_02.py
│   └── 03-<name>/
│       ├── instruction.md      # Incident / regression closer for Shift 3
│       ├── inject/
│       ├── solution/solve.py
│       └── tests/test_stage_03.py
├── tests/test_full_chain.py    # Cross-stage invariant & protected-config verifier
└── crucible/
    ├── valid/<case>/solve.py   # Independent full-chain solution (must score 1.0)
    └── invalid/<case>/solve.py # Saboteur regression control (must score < 1.0)
```

Generate a passing starter suite in one command:

```bash
relaybench new-task my-relay-suite --stages 3
relaybench verify --suite ./my-relay-suite
```
