# Blood Cowrie decoy

This experimental image runs one SSH decoy on Linux amd64. The Compose example
has only loopback, no host ports and no default route. It runs as UID and GID
10001 with a read-only root, no capabilities, no privilege escalation, 256 MiB
of memory and half a CPU. Only the log and state volumes need writes.
Xynprize engine selection is separate work.

## Local setup

Run from the repository root. Use a new project name and a private config
directory per decoy. The four files below are disposable examples. Use fake
accounts only. The log records what visitors type, including passwords.

```sh
mkdir -p blood/decoy/config
printf '%s\n' node-lab > blood/decoy/config/hostname
printf '%s\n' 'SSH-2.0-OpenSSH_9.8 Lab' > blood/decoy/config/banner
printf '%s\n' 'root:x:fixture' '*:x:!*' > blood/decoy/config/userdb.txt
printf '%s\n' '[{"path":"/opt/demo/info","data":"sample-data\n"}]' > blood/decoy/config/persona.json
docker compose -p blood-lab -f blood/decoy/compose.yaml up -d --build
```

Give UID 10001 read access to the configuration. The listener uses 2322 inside
the container. RSA, ECDSA and Ed25519 host keys are generated in `/state`
on first start. Keep that volume private and reuse it only for this decoy.
The SSH algorithms still follow the bridge's Debian profile even if the
banner names another system. Stop with `docker compose -p blood-lab -f
blood/decoy/compose.yaml down`. This preserves the keys and logs.

The hostname is a DNS name up to 128 bytes. The banner is one printable ASCII
SSH identification line without quotes, backslashes or equals signs.
The user database uses Cowrie's ordered rules. Use `[]` for no persona files.
The UTF-8 JSON overlay accepts up to 32 regular files, 8192 bytes per file
and 64 KiB total including JSON. Use canonical absolute virtual paths.
The engine supplies hostname and hosts files. Shadow, device and kernel paths
are reserved. Every new shell starts with the same unmodified seed.

For adaptive replies, mount just the agent's directory for this decoy at
`/xynprize/relay:ro`. The worker exchanges one JSON line over `shell.sock`
for an unsupported simple command. Without the socket or on a failed reply,
the local answer stands. No model key belongs in the decoy.

The agent should tail `/log/cowrie.json`. The image filters events to the IDs
recognized by the agent. It logs blocked wget and curl attempts without
creating a download request. Each destination gets its own event with the
expanded arguments, up to 64 events per command line. SCP and SFTP uploads have a 10 MiB limit.
The worker records the name, byte count and SHA-256, then discards the bytes
without writing the payload to disk.

Keep both volumes private. Each worker stages one pending event next to the
profile in `/state/cowrie.toml.events`. A failed write holds the worker and
prevents new SSH banners. Docker checks the journal every five seconds.
Free space or restore write access to resume. Recovery removes an incomplete
last line and replays the pending record before accepting new work. Preserve
the matching state and log volumes across restarts. A torn line from an
older image has no journal copy and cannot be reconstructed.

## Reproduce the checks

Use a local Xynprize checkout at `f2c777c` for the reference Python modules.
Both images run separately with the same limits and no route. A separate
client container shares only the loopback network namespace and the test
relay volume. The controller creates and removes its own containers and
volumes. It needs Docker access.

```sh
mkdir -p blood/build
docker build --platform linux/amd64 -f blood/Dockerfile --iidfile blood/build/image.id .
docker build --platform linux/amd64 -f blood/decoy/Dockerfile.client --iidfile blood/build/client.id blood/decoy
python3 blood/decoy/compare.py "$(cat blood/build/image.id)" "$(cat blood/build/client.id)" /path/to/xynprize/agent/xynprize_agent
```

The controller waits for the SSH listener, then waits five seconds before
sampling idle memory with Docker stats. The client times 40 sequential
interactive `whoami` round trips after one warmup, first in one shell and
then rotating among 20 shells. It holds each group open for the memory
sample. Client CPU and memory are outside the decoy cgroup.

The Blood run also checks login rules, host key persistence, private mounts,
session isolation, the agent relay with a fixture provider, local fallback
and a loopback download trap. It verifies a small SFTP upload and rejects
the first write above 10 MiB. Every line must pass the agent normalizer.

On Linux, run the log fault test with absolute paths to the bridge and worker.
It caps only its own processes, checks admission and health, and kills a
writer during a short append.

```sh
python3 blood/tests/check_decoy_log.py /path/to/cowrie-bridge /path/to/cowrie
python3 blood/tests/check_decoy_urls.py /path/to/cowrie /path/to/xynprize/agent/xynprize_agent/normalize.py
```

For the existing regressions, run `tests/check_review.py` with the bridge
and full worker from the image. Run the SSH and Telnet model fixtures in
[the transport lab](../docs/ssh-in-blood.md) with the compact worker. They
use a synthetic command absent from the full filesystem.

Blood 0.0.26 has a separate arm64 Linux archive. The pinned archive and
compiled runtime here are x86-64. An arm64 build needs its own verified
archive selection and native validation of the worker, bridge and resource
limits. The Dockerfile refuses that target until validated.
