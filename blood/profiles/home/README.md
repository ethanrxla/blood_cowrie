# Debian home profile

Pantry is a simulated Intel NUC running Debian 13 amd64. It serves a household
recipe app through nginx and Gunicorn, with PostgreSQL and nightly backups.
Accounts, logs, history and credentials are invented. Keep the bait in the
guest image. Never execute the example scripts on the host.

Build from the repository root with Python 3.11+, Blood 0.0.26, Clang and
Rust with edition 2024 support. Use fresh output and build directories.
BLOOD_SOURCE points at matching local archive sources for offline builds.
The build stages a disposable copy of the engine and shares the Debian
inventory, services, shell handlers and bridge changes with the cloud profile.

## Windows x64 (cmd.exe)

    set "BLOOD_SOURCE=D:\tools\blood"
    set "BLOOD_CC=D:\LLVM\bin\clang.exe"
    set "CARGO_TARGET_DIR=D:\agent-wt\bc-home\.al-target"
    python blood\profiles\home\build.py .al-win
    python -X utf8 blood\profiles\cloud\test_identity.py .al-win
    python -X utf8 blood\profiles\home\test_relay.py .al-win

Outputs are .al-win\sensor.exe, .al-win\cowrie-bridge.exe and .al-win\site.toml.
The two executables and the settings belong together.

## Linux x86-64

    python3 blood/profiles/home/build.py "$HOME/bc-home/out"
    python3 blood/profiles/cloud/test_identity.py "$HOME/bc-home/out"
    python3 blood/profiles/home/test_relay.py "$HOME/bc-home/out"

Outputs are sensor, cowrie-bridge and site.toml in the selected directory.

## Relay and tests

The settings leave listeners and Discord disabled. The operator supplies
userdb, host keys, log and recording paths, and enables SSH only behind
the trusted loopback hnh.exe relay. The bridge expects a PROXY v1 TCP4
header. Its destination supplies the guest address on 10.0.0.0/24.
The gateway is 10.0.0.1. A missing LAN destination in a standalone worker
or an off-subnet destination uses 10.0.0.42. The bridge rejects missing
or malformed headers. Transport events retain the reported endpoints.

The model setting uses local Ollama with qwen2.5-coder:3b. The shared
identity suite disables inference in a temporary config. The relay test
uses ephemeral loopback ports, checks the SSH banner and logged PROXY
endpoints without authenticating, and sends a separate framed worker
request to a mock model to check the site prompt and streamed output.
