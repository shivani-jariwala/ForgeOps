# ForgeOps

A local build accelerator for C++ microservices. It wraps Bazel with a Python orchestration layer that adds content-addressable caching, dependency-aware test selection, and a live terminal dashboard.

I built this to explore how teams can cut CI feedback loops from minutes to seconds without overhauling their existing build tooling. The core ideas (parallel builds, content hashing, selective testing) are borrowed from systems like Buck2 and Gradle's build cache, scaled down to something you can run on a laptop.

## How it works

```mermaid
flowchart LR
    subgraph Discovery
        A[orchestrator.py] -->|bazel query| B[find cc_binary targets]
    end

    subgraph Build
        B --> C{cache lookup}
        C -->|HIT: hash exists| D[skip build, use cached artifact]
        C -->|MISS: new hash| E[bazel build target]
        E --> F[store artifact in .build_cache/]
    end

    subgraph Telemetry
        D --> G[build_metrics.json]
        F --> G
        G --> H[dashboard.py]
    end
```

The orchestrator hashes each `.cpp` file with SHA-256 before building. If the hash matches a previous build, it pulls the binary from `.build_cache/` instead of invoking Bazel — bringing build time from ~2.7s down to ~0.001s for unchanged files.

## Selective testing

When you only change one file, there's no reason to test everything. The test runner reads a dependency graph and figures out which services are actually affected.

```mermaid
flowchart TD
    M["modified: common/config.h"] --> G["dependency_graph.json"]
    G --> A["auth_service — AFFECTED"]
    G --> D["data_service — AFFECTED"]
    G --> L["logger_service — SKIPPED"]

    A --> R["run tests"]
    D --> R
    L -.->|not affected| S["skip"]
```

In practice, changing `config.h` tests 2 out of 3 services. Changing a single `.cpp` tests just 1. Changing the shared `logging.h` tests all 3. The runner estimates time saved based on historical build durations.

## Project structure

```
ForgeOps/
├── services/                  # C++ microservices (Bazel targets)
│   ├── auth_service.cpp
│   ├── data_service.cpp       # has an intentional memory leak for cppcheck demo
│   ├── logger_service.cpp
│   └── BUILD
├── common/                    # shared headers
│   ├── config.h
│   └── logging.h
├── build_tools/               # Python tooling
│   ├── orchestrator.py        # parallel builds + telemetry
│   ├── cache_manager.py       # SHA-256 content-addressable cache
│   ├── test_runner.py         # dependency-aware selective testing
│   └── dashboard.py           # terminal UI (rich)
├── dependency_graph.json      # file → service mapping
├── MODULE.bazel               # Bazel workspace config
├── Dockerfile                 # reproducible build environment
├── .github/workflows/main.yml # CI pipeline
└── requirements.txt
```

## Getting started

**Prerequisites:** Python 3.9+, [Bazelisk](https://github.com/bazelbuild/bazelisk) (or Bazel 7.x)

```bash
pip install -r requirements.txt
```

**Build all services:**

```bash
python3 build_tools/orchestrator.py
```

First run compiles everything (cache misses). Second run with no code changes hits 100% cache — takes <10ms.

**Run selective tests:**

```bash
# only tests auth_service (skips data + logger)
python3 build_tools/test_runner.py --modified services/auth_service.cpp

# tests auth + data (they depend on config.h)
python3 build_tools/test_runner.py --modified common/config.h
```

**Launch the dashboard:**

```bash
python3 build_tools/dashboard.py
```

Shows build history, cache hit rates, and test selection metrics. Auto-refreshes every 2s — run it in a separate terminal alongside the orchestrator.

## CI pipeline

The GitHub Actions workflow runs on every push to `main`:

1. **Static analysis** — `cppcheck` scans all C++ code. Blocks the build if it finds issues (memory leaks, uninitialized vars, etc.)
2. **Build** — runs the orchestrator to compile all services

The pipeline is intentionally set up to fail right now — `data_service.cpp` has a memory leak that cppcheck catches. Fix the leak to get a green build.

## Docker

```bash
docker build -t forgeops .
docker run forgeops
```

Runs the full pipeline (cppcheck → orchestrator) in an isolated Ubuntu container with Bazel, Python, and cppcheck pre-installed.

## Numbers from local runs

| Metric | Value |
|---|---|
| Cold build (3 services, parallel) | ~2.7s |
| Warm build (100% cache hit) | ~0.003s |
| Cache hit vs miss speedup | ~1700x |
| Selective test skip rate | 33% (across varied scenarios) |

These are on a single laptop with 3 small services. The architecture scales — the cache is keyed by content hash, not filename, so it works correctly with any number of targets.

## Why Bazel

Bazel gives us hermetic builds (same inputs → same output), built-in parallelism, and content-based caching at the compiler level. The Python layer on top adds cross-build telemetry and the dependency-aware test selection that Bazel doesn't provide out of the box.

---

MIT License
