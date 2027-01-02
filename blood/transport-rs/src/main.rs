// SPDX-License-Identifier: BSD-3-Clause
#[cfg(target_os = "linux")]
mod decoy;
mod hello;
mod upload;
use russh::{
    Channel, ChannelId, Pty,
    server::{self, Auth, Msg, Session},
};
use std::{process::Stdio, sync::Arc, time::Duration};
use tokio::{
    io::{AsyncBufReadExt, AsyncReadExt, AsyncWriteExt, BufReader, Lines},
    process::{Child, ChildStdout, Command},
    sync::{Semaphore, oneshot},
    time::timeout,
};
fn login_methods() -> russh::MethodSet {
    [
        russh::MethodKind::PublicKey,
        russh::MethodKind::Password,
        russh::MethodKind::KeyboardInteractive,
    ][..]
        .into()
}

/// Stock Debian 13 sshd (openssh-server 1:10.0p1-7+deb13u4), in its order.
fn debian_algorithms() -> russh::Preferred {
    use russh::keys::{Algorithm, EcdsaCurve, HashAlg};
    use russh::{cipher, compression, kex, mac};
    russh::Preferred {
        kex: vec![
            kex::MLKEM768X25519_SHA256,
            kex::SNTRUP761X25519_SHA512,
            kex::SNTRUP761X25519_SHA512_OPENSSH,
            kex::CURVE25519,
            kex::CURVE25519_PRE_RFC_8731,
            kex::ECDH_SHA2_NISTP256,
            kex::ECDH_SHA2_NISTP384,
            kex::ECDH_SHA2_NISTP521,
            kex::EXTENSION_SUPPORT_AS_SERVER,
            kex::EXTENSION_OPENSSH_STRICT_KEX_AS_SERVER,
        ]
        .into(),
        key: vec![
            Algorithm::Rsa {
                hash: Some(HashAlg::Sha512),
            },
            Algorithm::Rsa {
                hash: Some(HashAlg::Sha256),
            },
            Algorithm::Ecdsa {
                curve: EcdsaCurve::NistP256,
            },
            Algorithm::Ed25519,
        ]
        .into(),
        cipher: vec![
            cipher::CHACHA20_POLY1305,
            cipher::AES_128_GCM,
            cipher::AES_256_GCM,
            cipher::AES_128_CTR,
            cipher::AES_192_CTR,
            cipher::AES_256_CTR,
        ]
        .into(),
        mac: vec![
            mac::UMAC_64_ETM,
            mac::UMAC_128_ETM,
            mac::HMAC_SHA256_ETM,
            mac::HMAC_SHA512_ETM,
            mac::HMAC_SHA1_ETM,
            mac::UMAC_64,
            mac::UMAC_128,
            mac::HMAC_SHA256,
            mac::HMAC_SHA512,
            mac::HMAC_SHA1,
        ]
        .into(),
        compression: vec![compression::NONE, compression::ZLIB_LEGACY].into(),
        ..russh::Preferred::DEFAULT
    }
}

type Error = Box<dyn std::error::Error + Send + Sync>;
type Result<T> = std::result::Result<T, Error>;

#[derive(Clone)]
struct Engine {
    cap: usize,
    line_bytes: usize,
    seconds: u64,
    peer: std::net::SocketAddr,
    local: std::net::SocketAddr,
    playback: bool,
    session: u64,
    exe: String,
    profile: String,
}
impl Engine {
    fn spawn(&self, mode: &str) -> Result<Child> {
        self.spawn_for(mode, "", "", false)
    }
    fn spawn_for(&self, mode: &str, user: &str, kind: &str, pty: bool) -> Result<Child> {
        Ok(self.command(mode, user, kind, pty).spawn()?)
    }
    fn command(&self, mode: &str, user: &str, kind: &str, pty: bool) -> Command {
        let mut command = Command::new(&self.exe);
        command
            .env("COWRIE_SHELL_USER", user)
            .env("COWRIE_SHELL_MODE", kind)
            .env("COWRIE_PTY", if pty { "1" } else { "0" })
            .env("COWRIE_PEER", self.peer.ip().to_string())
            .env("COWRIE_LOCAL_IP", self.local.ip().to_string())
            .env("COWRIE_PEER_PORT", self.peer.port().to_string())
            .env("COWRIE_LOCAL_PORT", self.local.port().to_string())
            .env("COWRIE_BRIDGE_ID", self.session.to_string())
            .args(["--config", &self.profile, mode])
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .kill_on_drop(true);
        command
    }
}
struct Worker {
    child: Child,
    lines: Lines<BufReader<ChildStdout>>,
}
struct Bridge {
    gone: tokio::sync::watch::Receiver<bool>,
    engine: Arc<Engine>,
    events: tokio::io::DuplexStream,
    ready: Option<oneshot::Sender<()>>,
    worker: Option<Worker>,
    idle_exec: Option<Worker>,
    stream: Option<Channel<Msg>>,
    transfer: bool,
    sftp: bool,
    channel: Option<ChannelId>,
    pending: Vec<u8>,
    right: Vec<u8>, // reversed suffix of the PTY input line
    history: std::collections::VecDeque<Vec<u8>>,
    depth: usize,
    draft: (Vec<u8>, Vec<u8>),
    escape: u8,
    cr: bool,
    pty: bool,
    user: String,
    prompt: String,
    reading_stdin: bool,
    hidden: bool, // the worker is reading a simulated password
    echo: Vec<u8>,
    last_status: u32,
    closed: bool,
}
async fn record_output(
    pipe: &mut tokio::io::DuplexStream,
    playback: bool,
    text: &str,
) -> Result<()> {
    if playback {
        let mut record = vec![b'T'];
        serde_json::to_writer(&mut record, text)?;
        record.push(b'\n');
        pipe.write_all(&record).await?;
    }
    Ok(())
}
async fn terminal_data(
    s: &mut Session,
    id: ChannelId,
    pipe: &mut tokio::io::DuplexStream,
    playback: bool,
    text: &str,
) -> Result<()> {
    s.data(id, text.as_bytes().to_vec())?;
    record_output(pipe, playback, text).await
}
impl Bridge {
    // Typed text goes back as one packet per client packet, like a PTY.
    fn flush_echo(&mut self, id: ChannelId, s: &mut Session) -> Result<()> {
        if !self.echo.is_empty() {
            s.data(id, std::mem::take(&mut self.echo))?;
        }
        Ok(())
    }

    // Edits in the middle of a line repaint it. At the end, plain echo is enough.
    fn show_edit(&mut self, id: ChannelId, s: &mut Session) -> Result<()> {
        if self.hidden {
            return Ok(());
        }
        self.flush_echo(id, s)?;
        self.redraw(id, s)
    }

    fn cursor_right(&mut self, remove: bool) {
        while let Some(b) = self.right.pop() {
            if !remove {
                self.pending.push(b);
            }
            if !matches!(self.right.last(), Some(128..=191)) {
                break;
            }
        }
    }

    fn remember(&mut self) {
        self.depth = 0;
        self.draft = Default::default();
        if self.pending.len() > 512
            || self.pending.first().is_none_or(|b| *b <= 32)
            || self.history.back() == Some(&self.pending)
            || std::str::from_utf8(&self.pending).is_err()
        {
            return;
        }
        if self.history.len() == 32 {
            self.history.pop_front();
        }
        self.history.push_back(self.pending.clone());
    }

    fn recall(&mut self, older: bool) -> bool {
        if older {
            if self.depth == self.history.len() {
                return false;
            }
            if self.depth == 0 {
                self.draft = (self.pending.clone(), self.right.clone());
            }
            self.depth += 1;
        } else {
            if self.depth == 0 {
                return false;
            }
            self.depth -= 1;
        }
        if self.depth == 0 {
            (self.pending, self.right) = std::mem::take(&mut self.draft);
        } else {
            self.pending
                .clone_from(&self.history[self.history.len() - self.depth]);
            self.right.clear();
        }
        true
    }

    // Editor output stays on this PTY and bypasses the playback pipe.
    fn redraw(&self, id: ChannelId, s: &mut Session) -> Result<()> {
        let visible = |line: &[u8]| {
            String::from_utf8_lossy(line)
                .chars()
                .filter(|c| !c.is_control() || *c == '\t')
                .collect::<String>()
        };
        let tail: Vec<_> = self.right.iter().rev().copied().collect();
        s.data(
            id,
            format!(
                "\r\x1b[2K{}{}\x1b7{}\x1b8",
                self.prompt,
                visible(&self.pending),
                visible(&tail)
            )
            .into_bytes(),
        )?;
        Ok(())
    }

    fn cursor_key(&mut self, b: u8) -> bool {
        let state = std::mem::take(&mut self.escape);
        let key = match (state, b) {
            (_, 27) => {
                self.escape = 1;
                return true;
            }
            (0, key) => key,
            (1, b'[' | b'O') => {
                self.escape = 2;
                return true;
            }
            (1, _) => return true,
            (2, b'3') => {
                self.escape = 3;
                return true;
            }
            (_, 32..=63) => {
                self.escape = 4;
                return true;
            }
            (3, b'~') => {
                self.cursor_right(true);
                return true;
            }
            (2, b'D') => 2,
            (2, b'C') => 6,
            (2, b'H') => 1,
            (2, b'F') => 5,
            _ => return true,
        };
        match key {
            1 | 2 => {
                while let Some(last) = self.pending.pop() {
                    self.right.push(last);
                    if key == 2 && last & 0xc0 != 0x80 {
                        break;
                    }
                }
            }
            5 => self.pending.extend(self.right.drain(..).rev()),
            6 => self.cursor_right(false),
            _ => return false,
        }
        true
    }

    async fn login(&mut self, user: &str, password: &str) -> Result<Auth> {
        // Keep the original lengths and send only complete UTF-8 characters.
        fn prefix(value: &str, limit: usize) -> &str {
            let mut end = value.len().min(limit);
            while !value.is_char_boundary(end) {
                end -= 1;
            }
            &value[..end]
        }
        let mut proc = self.engine.spawn("--auth")?;
        let input = serde_json::to_vec(&serde_json::json!({
            "user": prefix(user, 256), "password": prefix(password, 768),
            "username_bytes": user.len(), "password_bytes": password.len()
        }))?;
        proc.stdin.take().unwrap().write_all(&input).await?;
        if proc.wait().await?.success() {
            if let Some(tx) = self.ready.take() {
                let _ = tx.send(());
            }
            self.user = user.to_owned();
            return Ok(Auth::Accept);
        }
        // The default rejection removes password from the remaining methods.
        // Keep the configured choices until the connection's attempt cap.
        Ok(Auth::Reject {
            proceed_with_methods: Some(login_methods()),
            partial_success: false,
        })
    }
    async fn start(&mut self, kind: &str, id: ChannelId, s: &mut Session) -> Result<bool> {
        if self.transfer || self.worker.is_some() || self.channel != Some(id) {
            s.channel_failure(id)?;
            return Ok(false);
        }
        self.stream.take();
        if kind == "exec" && !self.pty && self.idle_exec.is_some() {
            self.worker = self.idle_exec.take();
            s.channel_success(id)?;
            return Ok(true);
        }
        let mut child = self
            .engine
            .spawn_for("--frames", &self.user, kind, self.pty)?;
        let mut lines = BufReader::new(child.stdout.take().unwrap()).lines();
        let ready = lines.next_line().await?.ok_or("missing shell prompt")?;
        self.prompt = serde_json::from_str(&ready)?;
        self.worker = Some(Worker { child, lines });
        s.channel_success(id)?;
        Ok(true)
    }
    async fn finish_shell(&mut self, id: ChannelId, s: &mut Session) -> Result<()> {
        if self.closed {
            return Ok(());
        }
        self.closed = true;
        if let Some(mut worker) = self.worker.take() {
            drop(worker.child.stdin.take());
            timeout(Duration::from_secs(2), worker.child.wait()).await??;
        }
        s.exit_status_request(id, self.last_status)?;
        s.eof(id)?;
        s.close(id)?;
        Ok(())
    }
    async fn line(&mut self, id: ChannelId, s: &mut Session, exec: bool) -> Result<bool> {
        let w = self.worker.as_mut().ok_or("no worker")?;
        self.pending.push(b'\n');
        w.child
            .stdin
            .as_mut()
            .ok_or("closed worker")?
            .write_all(&self.pending)
            .await?;
        self.pending.clear();
        // Input already sent still runs, but only for a moment after the visitor leaves.
        let mut gone = self.gone.clone();
        let left = async move {
            let _ = gone.wait_for(|gone| *gone).await;
            tokio::time::sleep(Duration::from_secs(2)).await;
        };
        tokio::pin!(left);
        loop {
            let row = tokio::select! {
                row = w.lines.next_line() => row?,
                () = &mut left => return Err("visitor left".into()),
            };
            let Some(row) = row else { break };
            let frame: serde_json::Value = serde_json::from_str(&row)?;
            match frame["kind"].as_str() {
                Some("data") => {
                    let text = frame["text"].as_str().ok_or("bad data")?;
                    let rendered = if self.pty {
                        text.replace('\n', "\r\n")
                    } else {
                        text.to_owned()
                    };
                    terminal_data(s, id, &mut self.events, self.engine.playback, &rendered).await?;
                }
                Some("end") => {
                    self.last_status = frame["status"].as_u64().ok_or("bad status")?.try_into()?;
                    self.hidden = frame["hidden"] == true;
                    self.reading_stdin = frame["stdin"] == true;
                    self.prompt = frame["prompt"].as_str().ok_or("missing prompt")?.to_owned();
                    // Reuse the process only within this authenticated connection.
                    // Blood constructs a fresh Session for each exec request.
                    if exec && !self.pty && frame["stop"] == false && frame["reusable"] == true {
                        self.idle_exec = self.worker.take();
                    }
                    if exec || frame["stop"] == true {
                        self.finish_shell(id, s).await?;
                        return Ok(false);
                    }
                    terminal_data(s, id, &mut self.events, self.engine.playback, &self.prompt)
                        .await?;
                    return Ok(true);
                }
                _ => return Err("invalid worker frame".into()),
            }
        }
        Err("worker stopped".into())
    }
}
fn address_label(value: &str) -> &str {
    if value.len() <= 253
        && value
            .bytes()
            .all(|c| c.is_ascii_alphanumeric() || b".:-_".contains(&c))
    {
        value
    } else {
        "[redacted]"
    }
}

impl server::Handler for Bridge {
    type Error = Error;
    async fn auth_succeeded(&mut self, session: &mut Session) -> Result<()> {
        let version = String::from_utf8_lossy(session.remote_sshid());
        let message = format!("V{}\n", serde_json::to_string(&version)?);
        self.events.write_all(message.as_bytes()).await?;
        Ok(())
    }
    async fn auth_publickey_offered(
        &mut self,
        _: &str,
        offer: server::PublicKeyOffer<'_>,
    ) -> Result<Auth> {
        // The simulation has no authorized keys. Only the computed SHA-256
        // fingerprint crosses this pipe, never a key blob or signature.
        let fingerprint = offer.public_key.fingerprint(russh::keys::HashAlg::Sha256);
        self.events
            .write_all(format!("K{fingerprint}\n").as_bytes())
            .await?;
        Ok(Auth::reject())
    }
    async fn auth_password(&mut self, user: &str, password: &str) -> Result<Auth> {
        self.login(user, password).await
    }
    async fn auth_keyboard_interactive<'a>(
        &'a mut self,
        user: &str,
        _: &str,
        response: Option<server::Response<'a>>,
    ) -> Result<Auth> {
        let Some(mut answers) = response else {
            return Ok(Auth::Partial {
                name: "".into(),
                instructions: "".into(),
                prompts: vec![("Password: ".into(), false)].into(),
            });
        };
        let Some(answer) = answers.next() else {
            return Ok(Auth::reject());
        };
        if answers.next().is_some() {
            return Ok(Auth::reject());
        }
        self.login(user, std::str::from_utf8(&answer)?).await
    }
    async fn channel_open_direct_tcpip(
        &mut self,
        _: Channel<Msg>,
        destination: &str,
        destination_port: u32,
        origin: &str,
        origin_port: u32,
        reply: server::ChannelOpenHandle,
        _: &mut Session,
    ) -> Result<()> {
        reply
            .reject(russh::ChannelOpenFailure::AdministrativelyProhibited)
            .await;
        // No DNS or network operation. Claimed origin is never a peer identity.
        let meta = serde_json::json!({
            "dst_ip":address_label(destination), "dst_port":destination_port,
            "orig_ip":address_label(origin), "orig_port":origin_port
        });
        self.events
            .write_all(format!("D{meta}\n").as_bytes())
            .await?;
        Ok(())
    }
    async fn channel_open_session(
        &mut self,
        c: Channel<Msg>,
        reply: server::ChannelOpenHandle,
        _: &mut Session,
    ) -> Result<()> {
        // A client can open another exec channel after the previous one closed.
        // Never reuse PTY state or history between channels.
        if self.closed && self.worker.is_none() && !self.transfer {
            self.channel = None;
            self.closed = false;
            self.pty = false;
            self.hidden = false;
            self.reading_stdin = false;
            self.cr = false;
            self.escape = 0;
            self.depth = 0;
            self.last_status = 0;
            self.pending.clear();
            self.right.clear();
            self.echo.clear();
            self.history.clear();
            self.draft = Default::default();
            self.prompt.clear();
        }
        if self.channel.is_none() {
            self.channel = Some(c.id());
            self.stream = Some(c);
            reply.accept().await;
        }
        Ok(())
    }
    async fn pty_request(
        &mut self,
        id: ChannelId,
        _: &str,
        width: u32,
        height: u32,
        _: u32,
        _: u32,
        _: &[(Pty, u32)],
        s: &mut Session,
    ) -> Result<()> {
        self.events
            .write_all(format!("W{width} {height}\n").as_bytes())
            .await?;
        self.pty = true;
        s.channel_success(id)?;
        Ok(())
    }
    async fn window_change_request(
        &mut self,
        id: ChannelId,
        width: u32,
        height: u32,
        _: u32,
        _: u32,
        s: &mut Session,
    ) -> Result<()> {
        self.events
            .write_all(format!("W{width} {height}\n").as_bytes())
            .await?;
        s.channel_success(id)?;
        Ok(())
    }
    async fn env_request(
        &mut self,
        id: ChannelId,
        name: &str,
        value: &str,
        s: &mut Session,
    ) -> Result<()> {
        // Never inherit the remote environment. Only terminal and locale
        // settings have a value in the event, all others are redacted.
        let valid_name =
            name.len() <= 64 && name.bytes().all(|b| b.is_ascii_alphanumeric() || b == b'_');
        let visible = matches!(name, "LANG" | "LC_ALL" | "LC_CTYPE" | "TERM")
            && value.len() <= 64
            && value
                .bytes()
                .all(|b| b.is_ascii_alphanumeric() || b"._-@".contains(&b));
        let meta = serde_json::json!({
            "name": if valid_name {name} else {"[redacted]"},
            "value": if visible {value} else {"[redacted]"}
        });
        self.events
            .write_all(format!("E{meta}\n").as_bytes())
            .await?;
        s.channel_success(id)?;
        Ok(())
    }
    async fn subsystem_request(
        &mut self,
        id: ChannelId,
        name: &str,
        s: &mut Session,
    ) -> Result<()> {
        if name != "sftp"
            || self.engine.cap == 0
            || self.channel != Some(id)
            || self.stream.is_none()
        {
            s.channel_failure(id)?;
            return Ok(());
        }
        self.transfer = true;
        s.channel_success(id)?;
        self.sftp = true;
        russh_sftp::server::run(
            self.stream.take().unwrap().into_stream(),
            upload::Sink {
                engine: self.engine.clone(),
                pending: None,
            },
        )
        .await;
        Ok(())
    }
    async fn shell_request(&mut self, id: ChannelId, s: &mut Session) -> Result<()> {
        if self.start("shell", id, s).await? {
            self.events.write_all(b"S").await?;
            terminal_data(s, id, &mut self.events, self.engine.playback, &self.prompt).await?;
        }
        Ok(())
    }
    async fn exec_request(&mut self, id: ChannelId, data: &[u8], s: &mut Session) -> Result<()> {
        if data == [3] || data.contains(&30) {
            s.channel_failure(id)?;
            return Ok(());
        }
        if data.starts_with(b"scp -t ") {
            if self.engine.cap == 0 || self.channel != Some(id) || self.stream.is_none() {
                s.channel_failure(id)?;
                return Ok(());
            }
            self.transfer = true;
            s.channel_success(id)?;
            let channel = self.stream.take().unwrap();
            let engine = self.engine.clone();
            let handle = s.handle();
            tokio::spawn(async move {
                let status = if upload::scp(channel, engine).await.is_ok() {
                    0
                } else {
                    1
                };
                let _ = handle.exit_status_request(id, status).await;
                let _ = handle.close(id).await;
            });
            return Ok(());
        }
        if self.start("exec", id, s).await? {
            self.events.write_all(b"S").await?;
            // One request is one command, however many lines it has. The worker restores them.
            let text = data.strip_suffix(b"\n").unwrap_or(data);
            self.pending.extend(
                text.iter()
                    .filter(|b| **b != 13)
                    .map(|b| if *b == 10 { 30 } else { *b }),
            );
            self.line(id, s, true).await?;
        }
        Ok(())
    }
    async fn data(&mut self, id: ChannelId, data: &[u8], s: &mut Session) -> Result<()> {
        if self.transfer {
            return Ok(());
        }
        if self.channel != Some(id) || self.worker.is_none() {
            return Err("unexpected data".into());
        }
        for &b in data {
            let skip = self.cr && b == 10;
            self.cr = b == 13;
            if skip {
                continue;
            }
            if matches!(b, 3 | 4 | 10 | 13) {
                self.flush_echo(id, s)?;
            }
            match b {
                3 => {
                    self.pending.clear();
                    self.right.clear();
                    self.escape = 0;
                    self.depth = 0;
                    self.draft = Default::default();
                    self.last_status = 130;
                    // The worker consumes this control record without dispatching a command.
                    let stdin = self
                        .worker
                        .as_mut()
                        .and_then(|w| w.child.stdin.as_mut())
                        .ok_or("closed worker")?;
                    stdin.write_all(b"\x03\n").await?;
                    let w = self.worker.as_mut().ok_or("no worker")?;
                    let row = w
                        .lines
                        .next_line()
                        .await?
                        .ok_or("missing interrupt prompt")?;
                    self.prompt = serde_json::from_str(&row)?;
                    self.hidden = false;
                    self.reading_stdin = false;
                    terminal_data(
                        s,
                        id,
                        &mut self.events,
                        self.engine.playback,
                        &format!("^C\r\n{}", self.prompt),
                    )
                    .await?;
                }
                12 if self.pty && self.escape == 0 => self.show_edit(id, s)?,
                16 | 14 if self.pty && self.escape == 0 => {
                    if self.recall(b == 16) {
                        self.show_edit(id, s)?;
                    }
                }
                b'A' | b'B' if self.pty && self.escape == 2 => {
                    self.escape = 0;
                    if self.recall(b == b'A') {
                        self.show_edit(id, s)?;
                    }
                }
                _ if self.pty && !matches!(b, 10 | 13) && self.cursor_key(b) => {
                    if self.escape == 0 {
                        self.show_edit(id, s)?;
                    }
                }
                21 if self.pty => {
                    self.pending.clear();
                    self.show_edit(id, s)?;
                }
                23 if self.pty => {
                    // Erase trailing blanks, then one word. ASCII delimiters
                    // cannot split a UTF-8 scalar, even across data packets.
                    while matches!(self.pending.last(), Some(b' ' | b'\t')) {
                        self.pending.pop();
                    }
                    while let Some(&last) = self.pending.last() {
                        if matches!(last, b' ' | b'\t') {
                            break;
                        }
                        self.pending.pop();
                    }
                    self.show_edit(id, s)?;
                }
                4 if self.pty && !self.right.is_empty() => {
                    self.cursor_right(true);
                    self.show_edit(id, s)?;
                }
                4 if self.pty && !self.pending.is_empty() => continue,
                4 if self.reading_stdin => {
                    self.pending.push(4);
                    if !self.line(id, s, false).await? {
                        break;
                    }
                }
                4 => {
                    self.finish_shell(id, s).await?;
                    break;
                }
                8 | 127 => {
                    // Backspace deletes one UTF-8 character, including across SSH packets.
                    let empty = self.pending.is_empty();
                    while let Some(last) = self.pending.pop() {
                        if last & 0xc0 != 0x80 {
                            break;
                        }
                    }
                    if self.pty && !empty {
                        if !self.right.is_empty() {
                            self.show_edit(id, s)?;
                        } else if !self.hidden {
                            self.echo.extend_from_slice(b"\x08 \x08");
                        }
                    }
                }
                10 | 13 => {
                    self.escape = 0;
                    self.pending.extend(self.right.drain(..).rev());
                    if self.pty {
                        let mut shown = String::new();
                        if !self.hidden {
                            if !self.reading_stdin {
                                self.remember();
                            }
                            shown = String::from_utf8_lossy(&self.pending).into_owned();
                        }
                        shown.push_str("\r\n");
                        s.data(id, b"\r\n".to_vec())?;
                        // The client already saw the line echoed. Playback gets the finished line.
                        record_output(&mut self.events, self.engine.playback, &shown).await?;
                    }
                    if !self.line(id, s, false).await? {
                        break;
                    }
                }
                _ if self.pending.len() + self.right.len() < self.engine.line_bytes => {
                    self.pending.push(b);
                    if self.pty && !self.hidden {
                        if self.right.is_empty() {
                            self.echo.push(b);
                        } else if b < 128 {
                            self.show_edit(id, s)?;
                        }
                    }
                }
                _ => return Err("line limit".into()),
            }
        }
        self.flush_echo(id, s)
    }
    async fn channel_close(&mut self, id: ChannelId, _: &mut Session) -> Result<()> {
        if self.channel == Some(id) && !self.transfer {
            self.worker.take();
            self.stream.take();
            self.closed = true;
        }
        Ok(())
    }
    async fn channel_eof(&mut self, id: ChannelId, s: &mut Session) -> Result<()> {
        if self.closed || self.channel != Some(id) {
            return Ok(());
        }
        if self.worker.is_some() {
            if !self.pty && !self.pending.is_empty() && !self.line(id, s, false).await? {
                return Ok(());
            }
            return self.finish_shell(id, s).await;
        }
        if self.sftp {
            s.exit_status_request(id, 0)?;
            s.eof(id)?;
        }
        s.close(id)?;
        self.closed = true;
        Ok(())
    }
}
/// PROXY protocol v1, sent by a relay on this machine: the visitor's address and ours.
async fn proxy_header(
    socket: &mut tokio::net::TcpStream,
) -> Option<(std::net::SocketAddr, std::net::SocketAddr)> {
    let mut line = vec![];
    while !line.ends_with(b"\r\n") {
        if line.len() == 107 {
            return None;
        }
        line.push(socket.read_u8().await.ok()?);
    }
    let text = std::str::from_utf8(&line).ok()?.trim_end();
    let [from, to, from_port, to_port] = text
        .strip_prefix("PROXY TCP4 ")?
        .split(' ')
        .collect::<Vec<_>>()[..]
    else {
        return None;
    };
    let end = |ip: &str, port: &str| {
        let ip = ip.parse::<std::net::Ipv4Addr>().ok()?;
        Some(std::net::SocketAddr::from((ip, port.parse::<u16>().ok()?)))
    };
    Some((end(from, from_port)?, end(to, to_port)?))
}

#[tokio::main]
async fn main() -> Result<()> {
    let mut args = std::env::args().skip(1);
    let exe = args.next().ok_or("expected worker path")?;
    #[cfg(target_os = "linux")]
    let exe = if exe == "--decoy" {
        decoy::prepare()?;
        "/bin/cowrie".to_owned()
    } else {
        exe
    };
    let engine = Arc::new(Engine {
        cap: 0,
        line_bytes: 0,
        seconds: 0,
        peer: ([127, 0, 0, 1], 0).into(),
        local: ([127, 0, 0, 1], 0).into(),
        playback: false,
        session: 0,
        exe,
        profile: args.next().ok_or("expected config path")?,
    });
    let settings = engine.spawn("--ssh-settings")?.wait_with_output().await?;
    if !settings.status.success() {
        return Err("SSH disabled or invalid profile".into());
    }
    let mut lines = std::str::from_utf8(&settings.stdout)?.lines();
    let values = lines
        .next()
        .ok_or("missing limits")?
        .split_whitespace()
        .map(str::parse::<u64>)
        .collect::<std::result::Result<Vec<_>, _>>()?;
    let [
        port @ 0..=65535,
        auth @ 1..=3600,
        idle @ 1..=3600,
        cap @ 0..=10485760,
        seconds @ 1..=600,
        total @ 1..=256,
        per_ip @ 1..=256,
        playback @ 0..=1,
        line_bytes @ 1..=32768,
        proxied @ 0..=1,
    ] = values[..]
    else {
        return Err("invalid SSH settings".into());
    };
    let mut config = server::Config::default();
    let banner = lines.next().ok_or("missing SSH identification")?;
    config.server_id = russh::SshId::Standard(banner.to_string().into());
    let key_path = lines.next().ok_or("missing host key setting")?;
    if key_path.is_empty() {
        config.keys.push(russh::keys::PrivateKey::random(
            &mut rand::rng(),
            russh::keys::Algorithm::Ed25519,
        )?);
    }
    // Debian has three host keys: RSA, ECDSA and Ed25519.
    for path in key_path.split(',').map(str::trim).filter(|p| !p.is_empty()) {
        config.keys.push(russh::keys::load_secret_key(path, None)?);
    }
    let address: std::net::Ipv4Addr = lines.next().ok_or("missing listen address")?.parse()?;
    let journal = lines.next() == Some("journal");
    config.preferred = debian_algorithms();
    config.max_auth_attempts = 6;
    config.methods = login_methods();
    // OpenSSH starts with a method-discovery request, not a password attempt.
    config.auth_rejection_time_initial = Some(Duration::ZERO);
    config.inactivity_timeout = Some(Duration::from_secs(idle));
    let config = Arc::new(config);
    let listener = tokio::net::TcpListener::bind((address, port as u16)).await?;
    println!("{}", listener.local_addr()?.port());
    let slots = Arc::new(Semaphore::new(total as usize));
    let mut peers =
        std::collections::BTreeMap::<std::net::IpAddr, std::sync::Weak<Semaphore>>::new();
    loop {
        // A visitor can vanish before we get here. That must not stop the listener.
        let Ok((mut socket, mut peer)) = listener.accept().await else {
            tokio::time::sleep(Duration::from_millis(50)).await;
            continue;
        };
        let Ok(mut local) = socket.local_addr() else {
            continue;
        };
        if proxied == 1 {
            let header = timeout(Duration::from_secs(1), proxy_header(&mut socket)).await;
            let Ok(Some(ends)) = header else { continue };
            (peer, local) = ends;
        }
        let _ = socket.set_nodelay(true);
        let Ok(slot) = slots.clone().try_acquire_owned() else {
            continue;
        };
        peers.retain(|_, entry| entry.strong_count() > 0);
        let entry = peers.entry(peer.ip()).or_default();
        let limit = entry
            .upgrade()
            .unwrap_or_else(|| Arc::new(Semaphore::new(per_ip as usize)));
        *entry = Arc::downgrade(&limit);
        let Ok(peer_slot) = limit.try_acquire_owned() else {
            continue;
        };
        let (tx, rx) = oneshot::channel();
        let connection = Arc::new(Engine {
            cap: cap as usize,
            line_bytes: line_bytes as usize,
            seconds,
            peer,
            local,
            playback: playback == 1,
            session: rand::random(),
            ..(*engine).clone()
        });
        let Ok(mut logger) = connection.spawn("--transport-events") else {
            continue;
        };
        // Wait for the recorded connection before sending even the SSH banner.
        // Backpressure here also bounds the number of queued logger processes.
        if journal && !matches!(logger.stdout.take().unwrap().read_u8().await, Ok(b'1')) {
            continue;
        }
        let mut pipe = logger.stdin.take().unwrap();
        let (events, mut reader) = tokio::io::duplex(8192);
        let (hello_tx, hello_rx) = oneshot::channel();
        let (gone_tx, gone) = tokio::sync::watch::channel(false);
        let socket = hello::Hello::new(socket, hello_tx, gone_tx);
        tokio::spawn(async move {
            if let Ok(frame) = hello_rx.await {
                let _ = pipe.write_all(frame.as_bytes()).await;
            }
            let _ = tokio::io::copy(&mut reader, &mut pipe).await;
            drop(pipe);
            let _ = logger.wait().await;
        });
        let handler = Bridge {
            gone,
            engine: connection,
            events,
            ready: Some(tx),
            stream: None,
            transfer: false,
            sftp: false,
            channel: None,
            worker: None,
            idle_exec: None,
            pending: vec![],
            right: vec![],
            history: Default::default(),
            depth: 0,
            draft: Default::default(),
            escape: 0,
            cr: false,
            pty: false,
            user: String::new(),
            prompt: String::new(),
            reading_stdin: false,
            hidden: false,
            echo: vec![],
            last_status: 0,
            closed: false,
        };
        let cfg = config.clone();
        tokio::spawn(async move {
            let _permits = (slot, peer_slot);
            let deadline = tokio::time::Instant::now() + Duration::from_secs(auth);
            let Ok(Ok((_handle, session))) =
                tokio::time::timeout_at(deadline, server::start_stream(cfg, socket, handler)).await
            else {
                return;
            };
            tokio::pin!(session);
            tokio::select! {
            _=&mut session=>{},
            Ok(Ok(()))=tokio::time::timeout_at(deadline,rx)=>{let _=timeout(Duration::from_secs(3600),session).await;},
            _=tokio::time::sleep_until(deadline)=>{}
            }
        });
    }
}
