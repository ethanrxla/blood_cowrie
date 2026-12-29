# Blood worker and transport status

The seed worker serves one simulated session on stdin/stdout. No listener or
SSH implementation is built here. With --frames, each LF-delimited command
produces data records and a final end record. Keep diagnostics on stderr.
Never attach a host shell or a real PTY to the simulation.

## Local configuration

Pass --config cowrie.toml first. Without it the default is 4096 bytes and
no events. The local profile accepts named sections, whole-line comments
and one key = value per line. Both active fields are required. The file is
operator supplied, read as UTF-8 and checked against 16 KiB after reading.
This is a restricted reader, without general TOML quoting or inline comments.

* limits.line_bytes sets the UTF-8 byte ceiling (1 through 4096), excluding
  LF or CRLF. An oversized line is discarded through the delimiter or EOF.
* output.json_stderr emits one JSON object per lifecycle or command event.
  Sequence starts at one per command and zero for session boundaries.
  Status is zero on input and connect, the exit code on failure and close.
  Events omit input, output, credentials and addresses. IDs overlap Cowrie
  but this stream lacks its full schema, timestamps and session correlation.
  A failed event here means any nonzero command result.

The other sections are inactive references to src/cowrie/data/etc/cowrie.cfg.dist.
The reader skips their values except for rejecting enabled flags other than false.
The honeypot section carries hostname, auth_class, the local userdb path,
timeouts in seconds and the download ceiling in bytes. The shell section
carries arch and kernel_version. SSH and Telnet split listen_endpoints into
address and port. The llm and discord sections reserve backend and output
selection. Only the original --ollama and --port CLI options select a model
and its loopback port. Do not store credentials or webhook URLs here.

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
