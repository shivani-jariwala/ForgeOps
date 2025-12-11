FROM ubuntu:22.04

ENV DEBIAN_FRONTEND=noninteractive \
    BAZELISK_VERSION=v1.25.0

# System dependencies: C++ toolchain, Python, cppcheck, curl for fetching Bazelisk
RUN apt-get update && apt-get install -y --no-install-recommends \
        build-essential \
        clang \
        python3 \
        python3-pip \
        cppcheck \
        curl \
        git \
        ca-certificates \
    && rm -rf /var/lib/apt/lists/*

# Install Bazelisk as the "bazel" binary
RUN curl -fSL "https://github.com/bazelbuild/bazelisk/releases/download/${BAZELISK_VERSION}/bazelisk-linux-amd64" \
        -o /usr/local/bin/bazel \
    && chmod +x /usr/local/bin/bazel

# Python dependencies
COPY requirements.txt /tmp/requirements.txt
RUN pip3 install --no-cache-dir -r /tmp/requirements.txt

WORKDIR /workspace
COPY . /workspace

# Default: run the full pipeline — static analysis then build
CMD ["bash", "-c", "\
    echo '=== Stage 1: Static Analysis (cppcheck) ===' && \
    cppcheck --enable=all --error-exitcode=1 --suppress=missingIncludeSystem services/ && \
    echo '' && \
    echo '=== Stage 2: Build Orchestrator ===' && \
    python3 build_tools/orchestrator.py \
"]
