// SPDX-License-Identifier: BSD-3-Clause
//! The image accepts identity files, never an arbitrary worker configuration.
use super::Result;
use russh::keys::{Algorithm, EcdsaCurve, PrivateKey, ssh_key::LineEnding};
use std::fs::{self, File};
use std::io::{Read, Write};
use std::os::unix::fs::OpenOptionsExt;
use std::path::Path;

fn line(path: &str, limit: u64) -> Result<String> {
    let mut text = String::new();
    File::open(path)?
        .take(limit + 3)
        .read_to_string(&mut text)?;
    let value = text.strip_suffix('\n').unwrap_or(&text);
    let value = value.strip_suffix('\r').unwrap_or(value);
    if value.is_empty()
        || value.len() as u64 > limit
        || !value
            .bytes()
            .all(|b| (32..=126).contains(&b) && !matches!(b, b'=' | b'"' | b'\\'))
    {
        return Err(format!("invalid {path}").into());
    }
    Ok(value.to_owned())
}

fn host_key(name: &str, algorithm: Algorithm) -> Result<String> {
    let path = format!("/state/ssh_host_{name}_key");
    if !Path::new(&path).try_exists()? {
        let key = PrivateKey::random(&mut rand::rng(), algorithm)?;
        let tmp = format!("{path}.new");
        let mut file = File::options()
            .write(true)
            .create(true)
            .truncate(true)
            .mode(0o600)
            .open(&tmp)?;
        file.write_all(key.to_openssh(LineEnding::LF)?.as_bytes())?;
        file.sync_all()?;
        fs::rename(tmp, &path)?;
    }
    // A damaged or unreadable key must fail startup, never rotate silently.
    Ok(path)
}

pub fn prepare() -> Result<()> {
    let hostname = line("/config/hostname", 128)?;
    if hostname.split('.').any(|label| {
        label.is_empty()
            || label.len() > 63
            || label.starts_with('-')
            || label.ends_with('-')
            || !label
                .bytes()
                .all(|b| b.is_ascii_alphanumeric() || b == b'-')
    }) || matches!(hostname.to_ascii_lowercase().as_str(), "phil" | "svr04")
    {
        return Err("invalid decoy hostname".into());
    }
    let banner = line("/config/banner", 253)?;
    if !banner.starts_with("SSH-2.0-") || banner.len() == 8 {
        return Err("invalid SSH identification".into());
    }
    let db = File::open("/config/userdb.txt")?.metadata()?;
    if !db.is_file() || db.len() == 0 || db.len() > 65536 {
        return Err("invalid decoy userdb".into());
    }
    let keys = [
        host_key("rsa", Algorithm::Rsa { hash: None })?,
        host_key(
            "ecdsa",
            Algorithm::Ecdsa {
                curve: EcdsaCurve::NistP256,
            },
        )?,
        host_key("ed25519", Algorithm::Ed25519)?,
    ]
    .join(",");
    let profile = format!(
        r#"[limits]
line_bytes = 4096
max_connections = 20
per_ip = 20
[output]
xynprize = true
json_stderr = false
json_file = "/log/cowrie.json"
omit_empty = true
[honeypot]
hostname = "{hostname}"
sensor_name = "{hostname}"
userdb = "/config/userdb.txt"
persona = "/config/persona.json"
download_limit_size = 10485760
[ssh]
host_key = "{keys}"
ssh_version = "{banner}"
enabled = true
address = "0.0.0.0"
port = 2322
[llm]
backend = "relay"
"#
    );
    fs::write("/state/cowrie.toml", profile)?;
    Ok(())
}
