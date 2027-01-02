// SPDX-License-Identifier: BSD-3-Clause
use super::{Arc, AsyncWriteExt, Duration, Engine, timeout};
use russh_sftp::protocol::*;
use tokio::time::Instant;

// This untrusted label is only for the log. Never use it on the local FS.
fn upload_label(path: &[u8]) -> String {
    let name = path
        .rsplit(|&b| matches!(b, b'/' | b'\\'))
        .next()
        .unwrap_or_default();
    String::from_utf8_lossy(name)
        .chars()
        .take(255)
        .map(|c| if c.is_control() { '?' } else { c })
        .collect()
}

impl Engine {
    async fn store(&self, bytes: &[u8], name: &str) -> super::Result<()> {
        if self.cap == 0 || bytes.len() > self.cap {
            return Err("upload disabled or oversized".into());
        }
        let mut proc = self
            .command("--upload", "", "", false)
            .env("COWRIE_UPLOAD_FILENAME", name)
            .spawn()?;
        timeout(Duration::from_secs(self.seconds), async {
            proc.stdin.take().unwrap().write_all(bytes).await?;
            proc.wait().await
        })
        .await??
        .success()
        .then_some(())
        .ok_or_else(|| "quarantine failed".into())
    }
}

pub struct Sink {
    pub engine: Arc<Engine>,
    pub pending: Option<(Instant, Vec<u8>, String)>,
}
fn ok(id: u32) -> Status {
    Status {
        id,
        status_code: StatusCode::Ok,
        error_message: String::new(),
        language_tag: String::new(),
    }
}
impl russh_sftp::server::Handler for Sink {
    type Error = StatusCode;
    fn unimplemented(&self) -> StatusCode {
        StatusCode::OpUnsupported
    }
    async fn realpath(&mut self, id: u32, _: SftpString) -> Result<Name, StatusCode> {
        Ok(Name {
            id,
            files: vec![File::dummy("/home/guest")],
        })
    }
    async fn stat(&mut self, _: u32, _: SftpString) -> Result<Attrs, StatusCode> {
        Err(StatusCode::NoSuchFile)
    }
    async fn open(
        &mut self,
        id: u32,
        path: SftpString,
        flags: OpenFlags,
        _: FileAttributes,
    ) -> Result<Handle, StatusCode> {
        if self.pending.is_some()
            || !flags.contains(OpenFlags::WRITE)
            || flags.intersects(OpenFlags::READ | OpenFlags::APPEND)
        {
            return Err(StatusCode::PermissionDenied);
        }
        self.pending = Some((Instant::now(), vec![], upload_label(path.as_bytes())));
        Ok(Handle {
            id,
            handle: "upload".to_string().into(),
        })
    }
    async fn write(
        &mut self,
        id: u32,
        h: SftpHandle,
        offset: u64,
        data: Vec<u8>,
    ) -> Result<Status, StatusCode> {
        let (start, mut bytes, name) = self.pending.take().ok_or(StatusCode::Failure)?;
        if h.as_bytes() != b"upload"
            || offset != bytes.len() as u64
            || bytes.len() + data.len() > self.engine.cap
            || start.elapsed().as_secs() >= self.engine.seconds
        {
            return Err(StatusCode::Failure);
        }
        bytes.extend(data);
        self.pending = Some((start, bytes, name));
        Ok(ok(id))
    }
    async fn fsetstat(
        &mut self,
        id: u32,
        h: SftpHandle,
        _: FileAttributes,
    ) -> Result<Status, StatusCode> {
        // Metadata is simulated. Never apply remote permissions to quarantine.
        if self.pending.is_none() || h.as_bytes() != b"upload" {
            return Err(StatusCode::Failure);
        }
        Ok(ok(id))
    }
    async fn close(&mut self, id: u32, h: SftpHandle) -> Result<Status, StatusCode> {
        let (start, bytes, name) = self.pending.take().ok_or(StatusCode::Failure)?;
        if h.as_bytes() != b"upload" || start.elapsed().as_secs() >= self.engine.seconds {
            return Err(StatusCode::Failure);
        }
        self.engine
            .store(&bytes, &name)
            .await
            .map_err(|_| StatusCode::Failure)?;
        Ok(ok(id))
    }
}

// Legacy SCP sink supports one C record.
pub async fn scp(
    channel: russh::Channel<russh::server::Msg>,
    engine: Arc<Engine>,
) -> super::Result<()> {
    use tokio::io::AsyncReadExt;
    let mut io = channel.into_stream();
    timeout(Duration::from_secs(engine.seconds), async {
        io.write_all(&[0]).await?;
        let mut header = Vec::new();
        loop {
            let b = io.read_u8().await?;
            if b == 10 {
                break;
            }
            if header.len() >= 1024 {
                return Err("oversized SCP header".into());
            }
            header.push(b);
        }
        let mut fields = std::str::from_utf8(&header)?.splitn(3, ' ');
        let mode = fields.next().unwrap_or("");
        if mode.len() != 5
            || !mode.starts_with('C')
            || !mode.as_bytes()[1..]
                .iter()
                .all(|b| matches!(b, b'0'..=b'7'))
        {
            return Err("invalid mode".into());
        }
        let len = fields.next().ok_or("missing length")?.parse::<usize>()?;
        let name = upload_label(fields.next().ok_or("missing name")?.as_bytes());
        if len > engine.cap {
            return Err("invalid transfer".into());
        }
        io.write_all(&[0]).await?;
        let mut payload = vec![0; len];
        io.read_exact(&mut payload).await?;
        if io.read_u8().await? != 0 {
            return Err("transfer failed".into());
        }
        engine.store(&payload, &name).await?;
        io.write_all(&[0]).await?;
        io.shutdown().await?;
        Ok(())
    })
    .await?
}
