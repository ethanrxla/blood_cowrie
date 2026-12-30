// SPDX-License-Identifier: BSD-3-Clause
//! Observe only the initial cleartext SSH identification and first packet.
//! russh receives the original bytes and owns validation and negotiation.
use std::{
    io,
    pin::Pin,
    task::{Context, Poll},
};
use tokio::{
    io::{AsyncRead, AsyncWrite, AsyncWriteExt, DuplexStream, ReadBuf},
    net::{TcpStream, tcp::OwnedWriteHalf},
    sync::{oneshot, watch},
};

pub struct Hello {
    input: DuplexStream,
    output: OwnedWriteHalf,
    initial: Option<Initial>,
}
struct Initial {
    tx: oneshot::Sender<String>,
    version: bool,
    buffer: Vec<u8>,
}
impl Hello {
    /// Read in the background, so a hang-up is noticed while a command is running.
    /// `gone` turns true when the peer closes. Unread input still reaches russh.
    pub fn new(stream: TcpStream, tx: oneshot::Sender<String>, gone: watch::Sender<bool>) -> Self {
        let (mut socket, output) = stream.into_split();
        let (mut feed, input) = tokio::io::duplex(65536);
        tokio::spawn(async move {
            tokio::select! {
                _ = tokio::io::copy(&mut socket, &mut feed) => {}
                _ = gone.closed() => {}
            }
            let _ = gone.send(true);
            let _ = feed.shutdown().await;
        });
        Self {
            input,
            output,
            initial: Some(Initial {
                tx,
                version: true,
                buffer: Vec::new(),
            }),
        }
    }
}
impl Initial {
    // No raw packet, cookie or trailing bytes cross the worker boundary.
    fn feed(mut self, incoming: &[u8]) -> Option<Self> {
        for &byte in incoming {
            if self.version {
                if byte == b'\n' {
                    if !self.buffer.starts_with(b"SSH-") {
                        return None;
                    }
                    self.version = false;
                    self.buffer.clear();
                } else if self.buffer.len() < 255 {
                    self.buffer.push(byte);
                } else {
                    return None;
                }
                continue;
            }
            self.buffer.push(byte);
            if self.buffer.len() < 6 {
                continue;
            }
            let len = u32::from_be_bytes(self.buffer[..4].try_into().ok()?) as usize;
            if !(6..=35000).contains(&len) || !matches!(self.buffer[5], 20 | 30 | 32 | 34) {
                return None;
            }
            if self.buffer.len() == len + 4 {
                let pad = self.buffer[4] as usize;
                if pad < 4 {
                    return None;
                }
                let body = self.buffer.get(6..(len + 4).checked_sub(pad)?)?;
                if self.buffer[5] != 20 {
                    // No exchange algorithm has been agreed before KEXINIT.
                    let _ = self.tx.send(format!("U{}\n", self.buffer[5]));
                    return None;
                }
                let line = match name_lists(body) {
                    Some(lists) => format!("A{}\n", serde_json::to_string(&lists).ok()?),
                    None => format!("M{}\n", body.len()),
                };
                let _ = self.tx.send(line);
                return None;
            }
        }
        Some(self)
    }
}

fn name_lists(body: &[u8]) -> Option<Vec<&str>> {
    let mut data = body.get(16..)?;
    let mut lists = Vec::new();
    for i in 0..10 {
        let n = u32::from_be_bytes(data.get(..4)?.try_into().ok()?) as usize;
        data = &data[4..];
        let field = data.get(..n)?;
        if !field.iter().all(u8::is_ascii_graphic) {
            return None;
        }
        if matches!(i, 0 | 1 | 2 | 4 | 6 | 8) {
            lists.push(std::str::from_utf8(field).ok()?);
        }
        data = &data[n..];
    }
    (data.len() == 5).then_some(lists)
}

impl AsyncRead for Hello {
    fn poll_read(
        mut self: Pin<&mut Self>,
        cx: &mut Context<'_>,
        buf: &mut ReadBuf<'_>,
    ) -> Poll<io::Result<()>> {
        let start = buf.filled().len();
        let result = Pin::new(&mut self.input).poll_read(cx, buf);
        if let Poll::Ready(Ok(())) = result {
            if let Some(initial) = self.initial.take() {
                self.initial = initial.feed(&buf.filled()[start..]);
            }
        }
        result
    }
}
impl AsyncWrite for Hello {
    fn poll_write(
        mut self: Pin<&mut Self>,
        cx: &mut Context<'_>,
        buf: &[u8],
    ) -> Poll<io::Result<usize>> {
        Pin::new(&mut self.output).poll_write(cx, buf)
    }
    fn poll_flush(mut self: Pin<&mut Self>, cx: &mut Context<'_>) -> Poll<io::Result<()>> {
        Pin::new(&mut self.output).poll_flush(cx)
    }
    fn poll_shutdown(mut self: Pin<&mut Self>, cx: &mut Context<'_>) -> Poll<io::Result<()>> {
        Pin::new(&mut self.output).poll_shutdown(cx)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn fragmented_header_and_truncated_lists() {
        let (tx, mut rx) = oneshot::channel();
        let initial = Initial {
            tx,
            version: true,
            buffer: Vec::new(),
        };
        let initial = initial.feed(b"SSH-2.0-test\r").unwrap();
        let initial = initial.feed(b"\n\0\0\0\x0c\x04").unwrap();
        assert!(initial.feed(b"\x14abcdef\0\0\0\0ignored").is_none());
        assert_eq!(rx.try_recv().unwrap(), "M6\n");
    }

    #[test]
    fn valid_offer_at_every_split() {
        let mut body = vec![0; 16];
        for n in 0..10 {
            body.extend_from_slice(&1u32.to_be_bytes());
            body.push(b'a' + n);
        }
        body.extend_from_slice(&[0; 5]);
        let mut input = b"SSH-2.0-test\r\n".to_vec();
        input.extend_from_slice(&((body.len() + 9) as u32).to_be_bytes());
        input.extend_from_slice(&[7, 20]);
        input.extend_from_slice(&body);
        input.extend_from_slice(&[0; 7]);
        for split in 0..input.len() {
            let (tx, mut rx) = oneshot::channel();
            let initial = Initial {
                tx,
                version: true,
                buffer: Vec::new(),
            };
            let initial = initial.feed(&input[..split]).unwrap();
            assert!(initial.feed(&input[split..]).is_none());
            assert_eq!(
                rx.try_recv().unwrap(),
                "A[\"a\",\"b\",\"c\",\"e\",\"g\",\"i\"]\n"
            );
        }
    }
    #[test]
    fn only_pre_negotiation_exchange_messages_are_reported() {
        for message in [2, 30, 32, 34, 50] {
            let (tx, mut rx) = oneshot::channel();
            let initial = Initial {
                tx,
                version: false,
                buffer: Vec::new(),
            };
            assert!(
                initial
                    .feed(&[0, 0, 0, 12, 10, message, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0])
                    .is_none()
            );
            if matches!(message, 30 | 32 | 34) {
                assert_eq!(rx.try_recv().unwrap(), format!("U{message}\n"));
            } else {
                assert!(rx.try_recv().is_err());
            }
        }
    }
}
