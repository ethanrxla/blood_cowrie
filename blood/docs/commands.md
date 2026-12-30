# Shell command coverage

The baseline is the Python commands directory at seed 2ae30b3. A ported entry implements the stated behavior. Partial entries implement only the listed subset. Missing entries can still reach the model as a standalone command. Model output does not count as a port.

| Python module or fixture | Status | Implemented behavior and gaps |
| --- | --- | --- |
| base | Partial | whoami, users, hostname, history, help, date, w, who, yes (bounded), variable changes, chattr diagnostics, shift, loop control, true, false and Cowrie no-ops. Functions and return are bounded. Background lists run serially in isolated subshells and report job numbers and $!. No terminal reset or full job control. |
| bash | Partial | sh and bash accept -c, pipes, text scripts, nested prompts, positional arguments and exit codes. Multiline scripts up to 4096 bytes and 32 stages. Longer scripts run line by line. |
| fs, mkdir, rm, ls | Partial | pwd, cd including previous directory, cp, mv, touch, mkdir -p, rmdir, recursive overlay copy, move and removal, ls -laAd and dir. No recursive symlink copying or removal of immutable image directories. |
| chmod | Partial | Three octal digits, +x, a+x, -x and session-local mode display. No general symbolic expressions or complete access checks. |
| cat, headtail, echo | Partial | stdin and file reads, cat -n and -b, head and tail counts, echo -n and common -e escapes. Mixed stdout and stderr and some flags differ. |
| basename, printf | Partial | basename suffix and multiple names, dirname, printf supports repeated formats, argument-supplied width and precision, -v assignments, shell quoting, decimal/octal/hex integers, floating point and common escapes. General floating-point rounding and binary output differ. |
| sort, uniq, grep, wc, tr | Partial | Lexical sort -r/-u, adjacent deduplication -c/-d/-u, literal grep, fgrep and egrep -ivncq, wc lines, words, bytes and characters, tr supports byte ranges, common POSIX classes, deletion, complement, truncation and squeezing. No regex engine, numeric sort or locale handling. |
| awk, cut, sed | Partial | One print field, one delimited field and literal substitutions. No programs, regular expressions or in-place edits. |
| base64, tee, dd | Partial | Base64 with wrapped and unwrapped output, tee including append, bounded dd input, of= writes and byte counts. Redirected base64 decoding recognizes archives in full builds. Invalid UTF-8 from base64 decoding or simple printf byte escapes can pipe through cat, wc -c/-l and base64. Other binary consumers, arbitrary binary file storage and accurate transfer statistics remain incomplete. |
| find | Partial | One start path, type, depth, star and question-mark name filters. Traversal stops at 4,096 entries. |
| test, command, which | Partial | String and integer comparisons, selected file predicates, bracket form, command forwarding, command -v, which -a, absolute executable paths and option errors. |
| env, read, id, groups | Partial | Environment display and scoped assignments, read from terminal, here string, file or shared pipe with IFS and escapes, switched identities and common numeric and name options. Supplementary groups and exported variable tracking differ. |
| uname, free, nproc, uptime | Partial | Combined and long uname flags, free in fixed units, processor count and ignore option, formatted uptime from session display fields. No live host queries. |
| last, ifconfig | Partial | Require transport-provided login and boot strings or a synthetic interface description. |
| ps, cmdoutput.json | Partial | Full image supplies ps -e, -ef and aux process rows. Dynamic sshd, shell and command rows. Session signals remove simulated tasks from ps, top and numeric /proc lookups. Some columns, filtering, times and process lifetimes differ. |
| lspci | Ported | Static bundled output. |
| busybox, git, gcc | Partial | Local applet dispatch, simulated init, clone and status, empty executable placeholder for simulated compilation. No compiler or repository network access. |
| python, perl, php | Partial | Selected version, help, file checks and argument errors. No interactive interpreters. |
| su, sudo, passwd | Partial | Nested identity, su -c, hidden password prompts, retries, password changes and pipe input. Changes last one channel. Upstream sudo forwards stdin without prompting. Simple lists resume after prompts. Prompts nested inside compound clauses and complex flags differ. |
| at, crontab, service, kill, sleep | Partial | Empty queue, unknown job, crontab options, service status list, kill, pkill, pgrep, pidof and killall with selected signals, names, PID and user filters, and delayed worker replies. No process regex engine. No scheduler. |
| adduser, chpasswd, finger | Partial | Missing operands, piped change validation, simulated user lookup and selected errors. Interactive adduser and useradd simulate rollback and discard responses. No per-line delays. Valid chpasswd targets emit session-local events. |
| ethtool | Ported | Bundled lo, eth0, eth1 and fallback responses. |
| iptables, netstat, dig, ping, ssh, nc, ftpget, scp | Partial | Simulated dig records, bounded ping, netstat, iptables list and flush, SSH client prompts and selected usage and error responses. No host sockets or firewall changes. nc and ftpget lack live forwarding by design. Upload transport belongs to Job A. |
| wget, curl, tftp | Partial | Opt-in capped GET to quarantine, including one transfer in a simple command list. See engine-api.md for restrictions. No byte replay, piped transfers, TFTP DNS or custom ports. |
| tar, unzip | Partial | Full worker reads tar, gzip tar and ZIP member metadata from quarantined downloads and redirected base64 decoding. Listing, virtual placeholders, directory creation, sizes and modes. No link extraction, payload replay, general binary pipes or compressed tar formats beyond gzip. |
| apt, yum, shutdown | Partial | Help, versions, lock errors, apt moo, simulated reboot and shutdown. Simulated installation transcripts, apt placeholders and yum confirmation. Delays apply to the whole reply. |
| du, locate, enable, ulimit, nohup | Partial | Default du, bundled locate data, builtin listing and validation, core limit and local command forwarding. No detachment or full options. |
| top | Partial | Batch and interactive frames, q/Q, filters, memory and session processes. Batch output is bounded by 64 KiB and returned together after the requested delays. No TTY detection. |
| txtcmds | Partial | The full build imports files by basename, merging duplicate sync. As in the seed, nano, vi and vim show E558. Terminal control bytes are stripped on emission. |

## Filesystem and build

Run `python tools/build.py -o <worker-path>` in blood with the Blood toolchain on PATH. Use `--blood-source <matching-checkout>` for offline tar and zip dependencies. The compact image has no archive readers. The build stages the source and generated image in a temporary directory with an isolated compiler store. Pass `--entry cowrie.main` for the seed executable or `--honeyfs <directory>` for an operator-owned text overlay. The seed has no honeyfs directory. Keep operator images out of Git.

The trusted pickle reader rejects class loading. The converter compiles directory names, link targets, embedded text, static command files and process rows. It omits shadow contents and skips overlay symlinks and files over 32 KiB. The compact fixture checked into src/commands is regenerated by `python tools/image.py`. It contains selected directories and commands for development.

Lookups check the per-session vectors before immutable tables. Writes stay under /tmp and /home/guest with the seed's size and entry limits. A removal marker hides an image file in that session. The seed overlay supplies hostname, hosts and OS release. Guest replaces the original fixture account. Binary payloads, permissions, device semantics, link mutations and complete POSIX path handling remain incomplete.

## Parser boundaries

The parser supports lists, conditional chains, pipes, quotes, comments, input and output redirection, 1>, 2>, 2>>, 2>&1, variables, status, positional arguments, braced defaults, lengths, prefix and suffix trimming, tilde, both command substitution forms, field splitting, final-component * and ? patterns, integer arithmetic, negation and if/elif, for, while, until, simple case alternatives, brace groups, subshells and functions. A dispatch limits nested work to 256 command or loop steps. Interactive mode collects open quotes, trailing operators, common multiline clauses and bounded here documents. Here strings, quoted delimiters, tab stripping and parameter substitution are supported. No expansion invokes a host shell.

Remaining differences include nested case arms, substitutions in case patterns, here documents in substitutions or scripts, some multiline constructs, assignment expansion, recursive arithmetic variable expressions, mixed wildcard quoting, pipeline state and descriptor ordering. Some errors and diagnostics share one output buffer. The Python command suite has not been ported in full.

## Checking upstream examples

Run `python tools/compare_literals.py <full-worker>` to compare single-line literal run_line assertions in the read, top, printf, tr and which tests. The script parses the test source as data, starts each case in a fresh worker without downloads or model access and compares framed output bytes. It reports source line numbers for review. Pass `--strict` to fail on differences.

The sample at e0c55afb matched 38 of 77 isolated assertions. The counts were read 17/21, top 5/5, printf 6/29, tr 7/15 and which 3/7. This is not a Python Cowrie test run. The comparison omits setup, earlier commands, interactive follow-up input and terminal state. For example, read lines 46 and 160 expect variables assigned in earlier calls. Review those prerequisites before changing an implementation to match a single assertion.


## Integrated comparison

With the full image, tools/compare_literals.py matches 71 of 77 isolated
assertions. The optional --replay mode restores preceding literal run_line
and lineReceived calls from the same test method and compares the final
reply including prompts. It matches 75 of 77 (read 21/21, top 5/5,
printf 27/29, tr 15/15 and which 7/7). The remaining printf cases at lines
101 and 204 expect invalid Unicode sequences or binary control bytes.
The framed text path deliberately filters these. Replay does not execute
the upstream Python code or reproduce arbitrary test fixtures.
