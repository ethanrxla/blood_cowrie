# Offline command coverage

From the blood directory, point the parser at a private directory of Cowrie
JSONL files outside this checkout.

    python tools/command_tree.py /private/events
    python tests/test_command_tree.py
    python tests/check_tree.py /path/to/worker --tree /private/command-tree.json

The first command replaces the adjacent command-tree.json. Keep it private.
Rerun with the entire history to include new logs. Files are read in filename
order and lines in file order. Use chronological, non-overlapping exports.
Sessions are keyed by source IP, sensor and session ID. Each node counts
sessions reaching that prefix and distinct addresses. Children are ordered
by address count, then alphabetically. Repeating one path from one IP never
increases its rank. Shared addresses and rotating IPs can skew these counts.

Labels retain a fixed vocabulary of utilities, options and operators. Other
words are grouped into placeholders. This lossy tokenizer does not interpret
shell quoting. Lines over 1 MiB and malformed records are skipped. Only the
first 128 inputs per session, 4096 characters and 48 tokens per input are
considered. Memory grows with the number of sessions and distinct prefixes.

The comparison reads only aggregate utility counts to prioritize independent
synthetic cases. No logged command, argument or URL is used as program text.
It compares combined output and exit status in exec mode against disposable
Debian 13 slim with networking disabled. Docker is required for the default
reference runner. The separate sudo checks compare wrapped and unwrapped
worker responses because the reference image lacks sudo.
