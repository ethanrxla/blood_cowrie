# Blood transport lab

This branch runs an isolated IPv4 loopback simulation. Use synthetic credentials.
Neither transport opens a real PTY or invokes a host shell. The unchanged Python
Cowrie remains the reference implementation.

## Running the lab

From blood/, build the worker with Blood 0.0.26 and the temporary bridge with
`cargo build --locked --manifest-path transport-rs/Cargo.toml`. Keep build outputs
outside the checkout. Copy cowrie.toml into a private directory. Set the userdb
path to an ASCII lab account file. Use forward slashes for Windows paths. Enable
only the intended transport and choose port 0 to allocate an ephemeral port.

* SSH runs as `cowrie-bridge WORKER PROFILE`. It prints the selected port to
  stdout. The host key is an ephemeral Ed25519 key generated at startup.
* Telnet runs as `WORKER --config PROFILE --telnet`. It prints its port too.
  It serves one client at a time. Do not expose plaintext Telnet externally.
* Stdio runs as `WORKER --config PROFILE --frames`. Omit --frames for plain text.

Run these fixtures from blood/ with absolute executable paths. They create
temporary profiles, data and keys. The Windows SSH test uses Git for Windows
OpenSSH and its shell for a synthetic askpass helper.

    python src/config/check_worker.py WORKER
    python src/net/check_telnet.py WORKER
    python transport-rs/check_ssh.py BRIDGE WORKER
    python tests/probe.py WORKER --runs 1000

## Bridge contract

The bridge uses russh and russh-sftp for SSH framing. Blood owns the auth
decision, simulated command execution, events and quarantine storage. Every
worker receives --config PROFILE first. COWRIE_BRIDGE_ID is a random decimal
session ID shared by sibling workers. Diagnostics and optional JSON go to stderr.

| Mode | Input and result |
| --- | --- |
| --ssh-settings | Validates opt-in and prints port, auth and idle seconds, upload byte cap and upload seconds. A zero cap disables uploads. |
| --transport-events | A pipe per connection. D, E and W denote denied forwarding, environment and window requests. EOF ends the session. |
| --auth | One JSON object with user and password via stdin, bounded to 4096 bytes. Exit 0 accepts, 1 rejects, 2 signals bad input or config. |
| --frames | One LF-delimited command per line. JSON data frames carry text. The final end frame carries status, stop, source and timing. |
| --upload | One complete binary payload via stdin. Exit 0 means Blood atomically wrote the SHA-256 named file. No remote path or mode is passed. |
| --discord | Drain one snapshot of queued, redacted events. Requires explicit opt-in and a webhook in the consumer environment only. |

## Configuration and remaining differences

The reader accepts one key/value per line, whole-line comments and simple quoted
strings. The profile is limited to 16 KiB after reading. General TOML syntax is
unsupported. Unknown fields in some sections are ignored.

* limits.line_bytes sets the command ceiling from 1 through 4096. SSH additionally
  limits incoming lines to 4096. ssh and telnet split listen_endpoints into
  address and port. Only localhost with port 0 or 2322 (SSH) or 2323 (Telnet)
  is accepted. SSH allows four concurrent connections total and one channel per
  connection. authentication_timeout and idle_timeout are seconds. SSH also has
  a one-hour session ceiling. Telnet uses a completed-line idle deadline.
* honeypot.auth_class defaults to UserDB. userdb supports comments, empty
  passwords, literal matches, wildcard, ! denial, duplicate replacement and
  literal /text/ or /text/i searches. Unsupported regex operators fail closed
  when evaluated. Full Python regex compatibility needs a regex dependency.
  Missing account files fail closed. AuthRandom requires a private auth_state
  path. Its first two auth_class_parameters set the distinct attempt range.
  A locked state file retains digests, which are sensitive. One loopback
  identity is assumed. The third cache parameter is parsed but cross-IP reuse
  and Python state import are absent.
* honeypot.quarantine_dir must be an existing private, non-executable storage
  directory. Empty disables uploads. download_limit_size allows up to 10 MiB
  per file. download_idle_timeout is a transfer deadline in seconds. SFTP
  accepts sequential writes to one open handle. Legacy SCP supports a single
  C record. No directory recursion, reads or remote metadata changes. Set an
  external disk quota. No automatic retention or aggregate quota is provided.
* output.json_stderr emits eventid, session, timestamp, protocol, sequence and
  status. No credentials, command lines or peer addresses are sent. This is a
  subset of Cowrie events, without full field parity. An SSH connection has
  separate event and command writers, so records can arrive out of order.
  output.tty_dir enables UML-format local command output recordings. The
  directory must exist and be private. Output can contain sensitive text.
  Input, prompts and model deltas are omitted. Abrupt exits can omit close.
* discord.enabled requires a private discord.spool directory. Sessions enqueue
  redacted JSON independently of json_stderr. Run --discord with
  COWRIE_DISCORD_WEBHOOK set only for that process. A successful HTTP response
  renames a pending file to a sent receipt. On failure, rerun to retry. A crash
  after delivery can duplicate an alert. Disk errors fall back to stderr.
  There is no automatic scheduler, ordering guarantee or receipt cleanup.
* llm.backend selects disabled or ollama. Set llm.model and llm.port for the
  loopback endpoint. --ollama and --port override these in stdio mode. SSH
  uses the framed worker. Telnet currently dispatches local commands only.
  The HTTP reactor streams incrementally. The seed decoder exits at the model
  done record before draining the HTTP trailer, which can reset fixture sockets.
* hostname, arch and kernel_version remain shell integration settings.
  The simulated PTY acknowledges dimensions and env requests without applying
  them. It uses a fixed prompt. The banner and algorithm list are russh defaults.
  There is no Debian OpenSSH fingerprint parity or timing emulation.

## Blood 0.0.26 inventory

Checked the PC source tree under D:/tools/blood. The std/crypto tree includes
X25519, Ed25519, ChaCha20-Poly1305, AES-GCM and HMAC. The pkg/crypto service
also exposes Ed25519, HMAC and AES-GCM. Both READMEs warn that the code is
unaudited. Presence of primitives does not establish SSH interoperability.

No complete SSH transport package was found. Missing integration includes
packet framing and negotiation, Curve25519/ECDH exchange, host-key loading
and signatures (Ed25519/RSA), SSH-specific ChaCha20-Poly1305 and AES-GCM
packet protection, AES-CTR with MAC handling, rekeying and channel flow
control. RSA host-key support and a general ECDH interface were not verified.
Use reviewed implementations for cryptography.

pkg/tls implements TLS 1.3, pkg/noise generates procedural noise, and pkg/pty
spawns local processes. None supplies an SSH server. pkg/toml provides a full
parser but is outside the seed manifest. The local reader can be replaced
when package dependency changes are in scope.
