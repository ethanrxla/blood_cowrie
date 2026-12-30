# Blood shell integration

Use one Session {} per authenticated channel in namespace cowrie. Serialize calls on each channel and discard the session at disconnect. Pass one UTF-8 line without CR/LF, at most 4096 bytes, to `dispatch(mut s, line) -> Option<Reply>`. No host I/O occurs here.

* Some(reply) completes the line. Send safe_text(reply.text), retain reply.status (u8), and close after flushing when reply.stop is true. Empty output is valid. Output is LF-delimited where appropriate. The PTY adapter handles CRLF and prompts.
* None requests backend handling for one unsupported command. Never replay a compound line. Set s.status after fallback (127 when disabled) and call record_context(mut s, line) once after completing that fallback. Keep the same session for subsequent calls.
* For the seed worker, run_line owns emission, model fallback and bounded context. With --frames, read zero or more JSON data records with text, then one end record with status, stop, source and nanosecond timings relative to line dispatch. EOF before end is a worker failure. Do not mix channels on one worker.

Keep transport authentication, event logging, timeouts and input framing outside dispatch. Never pass input or generated text to a host shell.

## Streaming worker

From the blood directory, use `python tools/build.py -o <output-path>` for the full framed streaming worker. Use `blood build cowrie.worker.main -o <output-path>` for the compact fixture. Its arguments match the seed, including `--frames --ollama MODEL --port LOCAL_PORT`. Job A owns main.blood. The default seed entry still uses the buffering ClientFetch provider. Keep one Client.Reactor provider around the entire connection loop when wiring the default entry. The worker grants cleartext and private addresses only for the fixed loopback Ollama URL. Keep operator control of the port.

The generate function in stream.blood is the backend selection point. An adapter receives Config, Session, the unsupported command and a mutable Output. Return true only after a complete response. Emit each sanitized delta through emit and set out.sent at dispatch. The caller handles a false result, updates status and retains at most six command/status turns. Never replay model output as commands. The current Ollama adapter caps connect time at 500 ms, headers and idle at 5 s and total at 15 s. It limits the body to 512 KiB, records to 32 KiB each, and displayed output to 64 KiB.

Run `python tests/probe.py <worker-path>` with the streaming entry. The local fixture asserts that five requests share one TCP connection, sends a split UTF-8 scalar, delays the final record by 160 ms and checks fallback after HTTP 503. Its local measurement spans writing a command and reading the end frame. Model first-byte timing ends on the first complete data frame. These figures exclude SSH and a real inference service.

For session-aware displays, supply clock_text and uptime_text before dispatch. The last command needs login_text, boot_text and peer_text. Set interfaces to an operator-configured synthetic display for ifconfig. Set local_text, peer_port and ssh_version for netstat and the simulated SSH client. Only the virtual profile changes after that client dialogue. Defaults leave last and ifconfig unsupported. No host network or clock information is read by dispatch.

## Interactive input

For PTY lines enable s.interactive to collect incomplete commands across calls. The worker enables this. Set s.terminal false for exec requests to suppress background job notices. Here documents share an 8192-byte per-command body limit. Set s.user (Identity with name, uid, gid and home strings) and s.fs.cwd together at channel creation. After dispatch, while s.prompt.step is nonempty, disable echo only if private_input(s.prompt) is true, omit the shell prompt and feed the next line directly into dispatch. On EOF or interruption call abort_prompt(mut s) and restore echo. Never add these lines to model context. The adapter reads s.context, which dispatch maintains separately from the seed worker's legacy turns. For interactive top the same hidden-input flag suppresses shell echo and prompts. Feed q or Q to quit or call abort_prompt on interruption. Batch top returns complete frames together under the output limit. Password changes are simulated per channel. No host accounts are accessed. Nested su shells restore the caller on exit. The streaming worker sets waiting on end frames while a command owns input. It also sets hidden when echo should be suppressed. A read prompt or adduser profile question has waiting true and hidden false. The default seed entry still needs direct PTY integration.

## Quarantine

With downloads enabled, inspect s.pending after dispatch. If present, replace the provisional failure reply with finish_download(mut s, directory, max_bytes) exactly once before emission. Provide http.Call.FromClient over an isolated http.ClientFetch with allow_http true and allow_private_ips false, never the Ollama provider. Supply an existing private quarantine directory from configuration, never from command input. The maximum is 1 MiB and the network deadline is 15 seconds. Read s.artifact for the lower-case SHA-256 event field before the next call. The store uses an atomic file with mode 0600. Only an empty placeholder enters the virtual filesystem. No downloaded bytes enter dispatch, a host shell, or the model. The standalone streaming worker enables downloads only with --quarantine DIR. In full builds, use `--blood-source <matching-checkout>` to stage the tar and zip packages offline. The archive reader retains only bounded member metadata on the placeholder, up to 128 entries and 8 MiB of declared ZIP output or decompressed tar data. Member bodies are never exposed to the interpreter. The end frame includes sha256 (empty when no artifact was saved). The default seed entry leaves downloads disabled.

Set s.transfer_lists true only when the adapter consumes s.pending after each dispatch. The worker enables it with --quarantine. A simple list can pause for one transfer, then finish_download returns the combined output and resumes the suffix using the actual transfer status. The shell never evaluates downloaded content. Supported requests are HTTP(S) GET and TFTP octet reads (-g -r file [-l local] public-IPv4). TFTP requires an IPv4 literal and port 69, also accepts -c get file, pins the response peer after block one, and retries timeouts or duplicate blocks up to three times within the overall deadline. No redirects, pipeline downloads, nested transfers, stdout payload or TFTP upload support.

Run `python tools/check_tftp.py` to build a disposable test entry and verify transfer, duplicate handling, size limits and source-port checks on ephemeral loopback sockets. The production address policy is unchanged.

## Time and processes

Call set_clock(mut s, std.time.wall_ns()) before dispatch. The first call sets login time. Supply a positive shell_pid and next_pid above it when assigning a session process range. After dispatch, wait s.delay_ms before emitting the reply, subject to the channel timeout. The streaming worker does this itself. Delay applies to a complete input line. The worker does not impose delay on ordinary commands. set_clock refreshes uptime_text from the host uptime and elapsed time. Set peer_text separately.

## Host profile

Configure s.fs.host (HostProfile) with name, machine, release, build and starting uptime in seconds. Kernel and host commands and the generated /proc files use this profile. The filesystem image still supplies CPU and distribution data, so use a matching image. The command opening /proc/self determines its simulated name and PID. Numeric process directories use the full image, the current shell and its active command. Signals affect only this session. Redirections see the shell. Process status, stat and uptime fields are approximations. Only the worker updates its clock automatically.

## Integrated network worker

The SSH bridge supplies COWRIE_SHELL_USER and COWRIE_SHELL_MODE (shell or exec) alongside its session metadata. An SSH frame worker sends a JSON string with its initial prompt before commands. Each end frame carries prompt, hidden and waiting. A single ETX line aborts a dialogue and returns a JSON prompt string. Ordinary stdio clients retain the original framing. Telnet calls the same Blood functions directly. Downloads require quarantine_dir and use a separate client that rejects private IPs. The model reactor remains loopback-capable. Transport tests default to ephemeral loopback sockets. The optional LAN checks are outside the integration test run.

An end frame with reusable=true and stop=false permits the bridge to retain an exec process for the next exec channel on the same authenticated connection. The engine resets the session, filesystem, status, model context and user before consuming the next request. Interactive channels always start a separate worker. An older worker without this field is closed after each channel.

## Command stdin

When stdin is true in an end frame, the command owns input. Send an EOT
byte as a line to finish stdin and resume the shell. An interrupt discards
the pending data. Interactive cat streams lines, PHP accepts text without
executing it, and the other supported filters buffer at most OUTPUT_LIMIT
bytes. The transport excludes these lines from command recall and model
context. Redirection affects only the per-session virtual filesystem.
