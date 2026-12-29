# Blood shell integration

Use one Session {} per authenticated channel in namespace cowrie. Serialize calls on each channel and discard the session at disconnect. Pass one UTF-8 line without CR/LF, at most 4096 bytes, to `dispatch(mut s, line) -> Option<Reply>`. No host I/O occurs here.

* Some(reply) completes the line. Send safe_text(reply.text), retain reply.status (u8), and close after flushing when reply.stop is true. Empty output is valid. Output is LF-delimited where appropriate. The PTY adapter handles CRLF and prompts.
* None requests backend handling for one unsupported command. Never replay a compound line. Set s.status after fallback (127 when disabled). Keep the same session for subsequent calls.
* For the seed worker, run_line owns emission, model fallback and bounded context. With --frames, read zero or more JSON data records with text, then one end record with status, stop, source and nanosecond timings relative to line dispatch. EOF before end is a worker failure. Do not mix channels on one worker.

Keep transport authentication, event logging, timeouts and input framing outside dispatch. Never pass input or generated text to a host shell.
