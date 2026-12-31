# Blood transport lab

This is an IPv4 SSH and Telnet honeypot. The listeners are off by default. Once
enabled they accept connections from any network unless address is 127.0.0.1.
Neither transport opens a real PTY or invokes a host shell. The unchanged Python
Cowrie remains the reference implementation.

## Running the lab

From blood/, build the worker with Blood 0.0.26 and the temporary bridge with
`cargo build --release --locked --manifest-path transport-rs/Cargo.toml`. Keep build outputs
outside the checkout. Copy cowrie.toml into a private directory. Set the userdb
path to an ASCII lab account file. Use forward slashes for Windows paths. Enable
only the intended transport and choose port 0 to allocate an ephemeral port.

* SSH runs as `cowrie-bridge WORKER PROFILE`. It prints the selected port to
  stdout. The default is an ephemeral Ed25519 key. Set ssh.host_key to an
  existing unencrypted lab key outside the repository for a stable identity.
  Never reuse a production host key. ssh.ssh_version sets the identification
  line and defaults to the stock Debian 13 value. host_key accepts several paths
  separated by commas. Use an RSA, an ECDSA and an Ed25519 key, as Debian does.
* Telnet runs as `WORKER --config PROFILE --telnet`. It prints its port too.
  It serves max_connections clients at once, up to 64. Later ones wait. Negotiation emits cowrie.telnet.option
  with command, option_name and option_byte. NAWS reports width and height
  through cowrie.client.size. NEW-ENVIRON records bounded client.var events and
  flags suspicious USER values. It never changes login decisions. Invalid or oversized subnegotiation frames
  emit cowrie.telnet.error and end the connection.
* Stdio runs as `WORKER --config PROFILE --frames`. Omit --frames for plain text.

Run these fixtures from blood/ with absolute executable paths. They create
temporary profiles, data and keys. The Windows SSH test uses Git for Windows
OpenSSH and its shell for a synthetic askpass helper.

    python src/config/check_worker.py WORKER
    python src/auth/check_rules.py WORKER
    python src/net/check_telnet.py WORKER
    python transport-rs/check_ssh.py BRIDGE WORKER
    python tests/probe.py WORKER --runs 1000

## Bridge contract

The bridge uses russh and russh-sftp for SSH framing. Blood owns the auth
decision, simulated command execution, events and quarantine storage. Every
worker receives --config PROFILE first. COWRIE_BRIDGE_ID is a random decimal
session ID shared by sibling workers. COWRIE_PEER, COWRIE_PEER_PORT and
COWRIE_LOCAL_PORT come from the accepted socket. Diagnostics and optional JSON go to stderr.

| Mode | Input and result |
| --- | --- |
| --ssh-settings | Prints port, auth and idle seconds, upload bytes and seconds, total and per-IP limits, playback flag and command byte limit. Two more lines give identification and host key path. A zero byte cap disables uploads. |
| --transport-events | One pipe per connection. S denotes session start. A carries a JSON array of six comma-separated client name-lists, M the malformed KEXINIT body length and U an unexpected pre-negotiation message number. Each ends with LF. D and E carry LF-terminated JSON for refused forwarding and environment requests. W carries two space-separated dimensions, K a public key fingerprint, V a JSON client version and T a JSON output string. These four payloads end with LF. EOF closes playback and the session. Malformed or truncated frames finalize playback and close the session with status 1. |
| --auth | One JSON object with user and password via stdin, bounded to 4096 bytes. Exit 0 accepts, 1 rejects, 2 signals bad input or config. |
| --frames | One LF-delimited command per line. JSON data frames carry text. The final end frame carries status, stop, source and timing. |
| --upload | One complete binary payload via stdin. Exit 0 means Blood atomically wrote the SHA-256 named file. No remote path or mode is passed. |
| --discord | Drain one snapshot of queued events. Requires explicit opt-in and a webhook in the consumer environment only. |

## Configuration and remaining differences

The reader accepts one key/value per line, whole-line comments and simple quoted
strings. The profile is limited to 16 KiB after reading. General TOML syntax is
unsupported. Unknown fields in some sections are ignored.

* limits.line_bytes sets the command ceiling from 1 through 4096. The bridge enforces
  the configured ceiling on exec requests and shell input before dispatch. ssh and telnet split listen_endpoints into
  address and port. address takes any IPv4 address of this machine, 0.0.0.0 for
  all of them, or 127.0.0.1 for local testing. Any port is accepted. SSH allows one channel per connection. limits.max_connections
  and limits.per_ip default to 16 total and 4 per address and accept 1 to 256. authentication_timeout and idle_timeout are seconds. SSH also has
  a one-hour session ceiling. Telnet uses a completed-line idle deadline.
* honeypot.auth_class defaults to UserDB. userdb supports comments, empty
  passwords, literals, wildcards, ! denial, duplicate replacement and byte
  searches delimited by / with optional ASCII i flag. Supported expressions
  include absolute and line anchors, word boundaries, alternatives, groups,
  character classes, hexadecimal and octal byte escapes, repetition with optional lower bounds, lookahead and fixed-width lookbehind. Limits are 256 pattern bytes, 12 group levels, 512 input
  bytes and a per-expression evaluation budget. Unsupported syntax such as
  variable-width lookbehind fails closed. Numeric and named backreferences
  use a separate bounded evaluator with at most 32 groups, 2048 live paths
  per frontier and 100000 evaluation steps. Lookaround can use capture histories.
  Positive assertions commit to the first successful path in branch and
  greedy or lazy repetition order. Lookbehind accepts fixed-width references
  to previously closed groups. References to groups defined within the same
  lookbehind and variable-width references fail closed. Missing account files deny login.
* AuthRandom requires a private auth_state path. auth_class_parameters supplies
  the distinct-attempt range and FIFO cache capacity. The locked state file
  stores sensitive pair digests, up to 1024 peers and 8 MiB. Existing single-peer
  Blood state migrates to loopback on the next attempt. Python state import
  is unsupported. A new visitor replaces the oldest of the
  1024 peers. Both listeners log the visitor's real address. Blood exposes the
  peer address but not its port, so Telnet reports source port zero. When Telnet
  listens on 0.0.0.0 its events carry 0.0.0.0 as dst_ip.
  For a public decoy set auth_class = "AuthRandom", auth_class_parameters = "3,6,0"
  and auth_state to a persistent, private writable file under [honeypot].
  The range counts the successful pair too. This gives two to five
  distinct failures before acceptance. Zero disables shared acceptance across
  addresses. Repeated failed pairs do not advance the count. Protect the event
  log separately because it includes the submitted usernames and passwords.
  The SSH method probe counts toward the connection cap. A sixth distinct
  attempt can require reconnecting. A damaged or oversized state file moves
  to a private sibling .damaged (with a numeric suffix if needed) under the
  lock. The next attempt starts a fresh count with the configured threshold.
  SSH still rejects usernames over 128 bytes or passwords over 512 bytes.
  For audit, retain up to 256 username bytes and 768 password bytes, ending
  on a UTF-8 boundary. username_bytes and password_bytes give original byte
  counts. username_truncated and password_truncated flag shortened fields.
  Even all control bytes fit the 8 KiB worker request and the escaped pair
  takes at most 5 KiB per copy in JSON (also included in the message).
  Run python3 tests/check_random_ssh.py BRIDGE WORKER from blood/ on Linux to
  check the policy on disposable loopback listeners.
* honeypot.quarantine_dir must be an existing private, non-executable storage
  directory. Empty disables uploads. download_limit_size allows up to 10 MiB
  per file. download_idle_timeout is a transfer deadline in seconds. SFTP
  accepts sequential writes to one open handle. Legacy SCP supports a single
  C record. No directory recursion, reads or remote metadata changes. Captured
  files and terminal recordings each stop at output.storage_mb in total.
* cowrie.json rotates at 32 MiB to cowrie.json.<time>, keeping eight.
  Listeners refuse to start, and refuse visitors, when the log is not writable.
* ssh.proxy_protocol trusts a PROXY v1 header from a relay on this machine.
* output.json_file appends one JSON object per line in a private directory.
  A sibling lock file serializes worker writes. If the append fails the worker
  reports the error and falls back to stderr. output.json_stderr enables an
  independent copy on stderr. honeypot.sensor_name sets the sensor label.
  Fields include eventid, session, timestamp, protocol, sequence, message,
  status, endpoints, transfer digest and size, duration_ms, version, dimensions
  and architecture. Fields without data have empty or zero values. Version
  is reported after SSH authentication. Key offers are rejected. A
  cowrie.client.fingerprint event records only the SHA-256 fingerprint of the
  offered public key, without the key blob or signature. cowrie.login.success and
  cowrie.login.failed carry the attempted username and password, and
  cowrie.command.input carries the typed line. cowrie.command.failed identifies
  the failed lookup or rejected input. Bytes outside printable ASCII appear as \xNN. Treat the log as
  sensitive, because people sometimes type real passwords. Independent SSH event and command writers can emit out of order.
  This stream covers a subset of Cowrie events.
* output.tty_dir enables UML output records. Use an existing private directory.
  cowrie.log.open and cowrie.log.closed identify each recording by basename.
  The close record reports duration_ms and the on-disk byte count including
  record headers. Python Cowrie instead reports channel traffic bytes.
  SSH records the rendered payload, including prompts, CRLF and model deltas.
  Telnet records post-login prompts, local replies and streamed model output. Stdio records local
  replies. SSH PTY recordings also contain each submitted line. Output can contain sensitive text. An abrupt
  process exit can omit a close record.
* discord.enabled requires a private discord.spool directory. Sessions enqueue
  complete events, independently of json_stderr. Each alert shows the event,
  source address, sensor, session and message, including attempted passwords
  and commands. Attacker text sits in a code block with backticks replaced and
  mentions disabled. Text over 1600 bytes is cut in the alert only. Unreadable
  entries remain pending and cause a nonzero exit after other files are sent.
  Run --discord with
  COWRIE_DISCORD_WEBHOOK set only for that process. A successful HTTP response
  renames a pending file to a sent receipt. On failure, rerun to retry. A crash
  after delivery can duplicate an alert. Disk errors fall back to stderr.
  There is no automatic scheduler, ordering guarantee or receipt cleanup.
* llm.backend selects disabled or ollama. Set llm.model and llm.port for the
  loopback endpoint. --ollama and --port override these in stdio mode. SSH
  and Telnet use the same command dispatcher, streaming model and fallback.
  Telnet converts each output chunk to CRLF before sending and recording.
  The reactor streams incrementally. FinishModelBody drains up to two 4 KiB
  reads under the request deadlines after the decoder stops at a done record.
  This allows HTTP connection reuse without changing the shell decoder.
* arch is emitted with session parameters. hostname and kernel_version remain
  shell integration settings.
  Ctrl-C cancels pending line input and sets status 130. Ctrl-U clears the prefix before the cursor,
  Ctrl-W erases trailing spaces and tabs plus the preceding word, and
  backspace removes one UTF-8 scalar. SSH PTY and post-login Telnet support
  Left/Right, Home/End, Ctrl-B/F, Ctrl-A/E, Delete and Ctrl-D at the cursor.
  The pending suffix counts toward the line limit. Up/Down and Ctrl-P/N recall
  up to 32 post-login commands of at most 512 bytes, skipping consecutive
  duplicates and lines beginning with whitespace. Returning to the draft
  restores the cursor. Recall and Ctrl-L redraw the line for the connected
  client only. Editor redraws bypass playback. History lasts one session. Ctrl-D on an empty SSH line
  returns the most recent status to the client. Running commands are synchronous.
  Forwarding is always refused. Its event separates claimed orig_ip and
  orig_port from the socket peer. The requested destination is never resolved.
  The simulated PTY acknowledges dimensions and environment requests without
  applying them. Only bounded TERM, LANG, LC_ALL and LC_CTYPE tokens can
  appear as environment values. Other values are replaced with [redacted]. The Blood session supplies the prompt, including user, hostname, cwd and privilege marker.
  The SSH PTY echoes typed text unless the worker reports a hidden prompt.
* The identification, key exchange, host key, cipher, MAC and compression lists match
  openssh-server 1:10.0p1-7+deb13u4 on Debian 13, in order. check_ssh.py holds
  the captured values. The local russh patch adds RFC 4418 UMAC. The MAC order is
  umac-64-etm, umac-128-etm, hmac-sha2-256-etm, hmac-sha2-512-etm, hmac-sha1-etm,
  umac-64, umac-128, hmac-sha2-256, hmac-sha2-512, hmac-sha1 (all EtM and UMAC
  names end in `@openssh.com`). The loopback test forces each UMAC with
  AES-128-CTR and checks more than 1 MiB in each direction.
  Known differences remain. Keyboard-interactive is
  offered as well as publickey and password, to record clients that only use it.
  Timing is not emulated.

## Event coverage

The SSH observer reads at most a 255-byte identification line plus LF
and a first packet with a length field of at most 35000. It forwards bytes
unchanged to russh. Blood builds cowrie.client.kex from the offered lists
and computes HASSH using MD5 for compatibility only. This identifier does
not authenticate clients. The first-packet parser reports malformed KEXINIT
bodies with message number and length only, and reports unexpected exchange
messages 30, 32 and 34 before KEXINIT with an empty kexalg. It does not
inspect later packets, rekeys or encrypted data. No raw packet is logged.

The integrated producers cover 26 of 51 IDs in src/cowrie/core/eventids.py.
See [the event inventory](event-coverage.md) for triggers, field limitations and optional plugins.
Forwarding remains refused. The Discord consumer accepts the cowrie prefix.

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
