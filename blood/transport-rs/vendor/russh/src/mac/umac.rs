// SPDX-License-Identifier: Apache-2.0
//! RFC 4418 with OpenSSH's eight-byte nonce. The packet layer handles EtM.
#![forbid(unsafe_code)]
#![allow(clippy::indexing_slicing)] // Fixed-width RFC fields and derived key offsets.

use super::{Mac, MacAlgorithm};
use aes::{
    Aes128,
    cipher::{Block, BlockCipherEncrypt, KeyInit},
};
use subtle::{ConditionallySelectable, ConstantTimeEq};

pub(super) struct Algorithm<const N: usize>(pub(super) bool);

impl<const N: usize> MacAlgorithm for Algorithm<N> {
    fn key_len(&self) -> usize {
        16
    }
    fn make_mac(&self, key: &[u8]) -> Box<dyn Mac + Send> {
        Box::new(Umac::<N>::new(key, self.0))
    }
}

struct Umac<const N: usize> {
    etm: bool,
    pdf: Aes128,
    nh: [u32; 268],
    lanes: [Lane; 4],
}

struct Lane {
    k64: u64,
    k128: u128,
    ip: [u64; 8],
    translate: u32,
}

const P36: u64 = (1 << 36) - 5;
const MASK: u64 = 0x01ff_ffff_01ff_ffff;

// RFC 4418 §3.1. The counter starts at one, both fields are big-endian.
fn derive<const L: usize>(aes: &Aes128, index: u64) -> [u8; L] {
    let mut key = [0; L];
    for (i, dest) in key.chunks_mut(16).enumerate() {
        let mut block = Block::<Aes128>::default();
        block[..8].copy_from_slice(&index.to_be_bytes());
        block[8..].copy_from_slice(&(i as u64 + 1).to_be_bytes());
        aes.encrypt_block(&mut block);
        dest.copy_from_slice(&block[..dest.len()]);
    }
    key
}

fn field<const L: usize>(bytes: &[u8], start: usize) -> [u8; L] {
    let mut value = [0; L];
    value.copy_from_slice(&bytes[start..start + L]);
    value
}

impl<const N: usize> Umac<N> {
    fn new(key: &[u8], etm: bool) -> Self {
        let aes = Aes128::new(&field::<16>(key, 0).into());
        let pdf = Aes128::new(&derive::<16>(&aes, 0).into());
        let l1 = derive::<1072>(&aes, 1);
        let l2 = derive::<96>(&aes, 2);
        let ip = derive::<256>(&aes, 3);
        let translate = derive::<16>(&aes, 4);
        Self {
            etm,
            pdf,
            nh: std::array::from_fn(|i| u32::from_be_bytes(field(&l1, i * 4))),
            lanes: std::array::from_fn(|i| Lane {
                k64: u64::from_be_bytes(field(&l2, i * 24)) & MASK,
                k128: u128::from_be_bytes(field(&l2, i * 24 + 8))
                    & ((u128::from(MASK) << 64) | u128::from(MASK)),
                ip: std::array::from_fn(|j| u64::from_be_bytes(field(&ip, i * 64 + j * 8)) % P36),
                translate: u32::from_be_bytes(field(&translate, i * 4)),
            }),
        }
    }

    fn tag(&self, nonce: u64, msg: &[u8]) -> [u8; N] {
        let index = nonce % (16 / N) as u64;
        let mut pad = Block::<Aes128>::default();
        pad[..8].copy_from_slice(&(nonce ^ index).to_be_bytes());
        self.pdf.encrypt_block(&mut pad);
        let mut tag = field::<N>(&pad, index as usize * N);
        for (i, dest) in tag.chunks_exact_mut(4).enumerate() {
            let hash = self.lanes[i].hash(&self.nh[i * 4..], msg);
            for (byte, mask) in dest.iter_mut().zip(hash.to_be_bytes()) {
                *byte ^= mask;
            }
        }
        tag
    }
}

impl<const N: usize> Mac for Umac<N> {
    fn mac_len(&self) -> usize {
        N
    }
    fn is_etm(&self) -> bool {
        self.etm
    }
    fn compute(&self, seq: u32, payload: &[u8], output: &mut [u8]) {
        output.copy_from_slice(&self.tag(u64::from(seq), payload));
    }
    fn verify(&self, seq: u32, payload: &[u8], mac: &[u8]) -> bool {
        self.tag(u64::from(seq), payload)
            .as_slice()
            .ct_eq(mac)
            .into()
    }
}

// One L1 chunk. Even the empty message gets one zero-padded NH block.
fn nh(key: &[u32], chunk: &[u8]) -> u64 {
    let mut y = chunk.len() as u64 * 8;
    for i in 0..chunk.len().div_ceil(32).max(1) {
        let mut block = [0; 32];
        let len = (chunk.len() - i * 32).min(32);
        block[..len].copy_from_slice(&chunk[i * 32..i * 32 + len]);
        let word = |j: usize| {
            let m = u32::from_le_bytes(field(&block, j * 4));
            u64::from(m.wrapping_add(key[i * 8 + j]))
        };
        for j in 0..4 {
            y = y.wrapping_add(word(j) * word(j + 4));
        }
    }
    y
}

// Fold high limbs using 2^64 = 59 mod p. The masked key bounds the product.
// Evaluate both marker cases so the exceptional word does not cause a branch.
fn poly64(y: u64, k: u64, m: u64) -> u64 {
    let step = |acc: u64, w: u64| {
        let x = u128::from(acc) * u128::from(k) + u128::from(w);
        let x = u128::from(x as u64) + (x >> 64) * 59;
        let x = u128::from(x as u64) + (x >> 64) * 59;
        let (r, carry) = x.overflowing_sub((1u128 << 64) - 59);
        u64::conditional_select(&(r as u64), &(x as u64), (carry as u8).into())
    };
    let normal = step(y, m);
    let escaped = step(step(y, u64::MAX - 59), m.wrapping_sub(59));
    u64::conditional_select(&normal, &escaped, ((m >> 32) as u32).ct_eq(&u32::MAX))
}

// POLY128 is used only above 16 MiB (outside normal SSH packet sizes).
// Fixed-count double-and-add avoids a wide-integer dependency.
fn add128(a: u128, b: u128) -> u128 {
    let (sum, high) = a.overflowing_add(b);
    let (reduced, carry) = sum.overflowing_add(159);
    let mask = 0u128.wrapping_sub(u128::from(high | carry));
    (reduced & mask) | (sum & !mask)
}

fn poly128(y: u128, k: u128, m: u128) -> u128 {
    let step = |mut acc: u128, mut w: u128| {
        for i in 0..128 {
            w = add128(w, acc & 0u128.wrapping_sub((k >> i) & 1));
            acc = add128(acc, acc);
        }
        w
    };
    let normal = step(y, m);
    let escaped = step(step(y, u128::MAX - 159), m.wrapping_sub(159));
    let mask = 0u128.wrapping_sub(u128::from((m >> 96) as u32 == u32::MAX));
    (normal & !mask) | (escaped & mask)
}

impl Lane {
    fn hash(&self, key: &[u32], msg: &[u8]) -> u32 {
        let y = if msg.len() <= 1024 {
            u128::from(nh(key, msg))
        } else {
            let mut words = msg.chunks(1024).map(|chunk| nh(key, chunk));
            let short = words
                .by_ref()
                .take(1 << 14)
                .fold(1, |y, m| poly64(y, self.k64, m));
            if msg.len() <= 1 << 24 {
                u128::from(short)
            } else {
                let mut y = poly128(1, self.k128, u128::from(short));
                let mut tail = words.chain(std::iter::once(1 << 63));
                while let Some(hi) = tail.next() {
                    let word = (u128::from(hi) << 64) | u128::from(tail.next().unwrap_or(0));
                    y = poly128(y, self.k128, word);
                }
                y
            }
        };
        let sum: u64 = self
            .ip
            .iter()
            .enumerate()
            .map(|(i, k)| k * ((y >> (112 - i * 16)) as u16 as u64))
            .sum();
        (sum % P36) as u32 ^ self.translate
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use hex_literal::hex;

    #[test]
    fn rfc4418_and_boundaries() {
        // The appendix prints 64 and 96 bits. Nettle 3.9.1 supplies the
        // remaining 32 bits, boundary cases and corrected 2^25 vector.
        let key = b"abcdefghijklmnop";
        let nonce = u64::from_be_bytes(*b"bcdefghi");
        let short = Umac::<8>::new(key, false);
        let long = Umac::<16>::new(key, false);
        let check = |msg: &[u8], t64: [u8; 8], t128: [u8; 16]| {
            assert_eq!(short.tag(nonce, msg), t64, "64, len {}", msg.len());
            assert_eq!(long.tag(nonce, msg), t128, "128, len {}", msg.len());
        };
        check(
            &b"a".repeat(0),
            hex!("6e155fad26900be1"),
            hex!("32fedb100c79ad58f07ff7643cc60465"),
        );
        check(
            &b"a".repeat(1),
            hex!("90f5ec9a9d248be8"),
            hex!("cc1e6827b7cd2d51f910c55f63acb9ca"),
        );
        check(
            &b"a".repeat(3),
            hex!("44b5cb542f220104"),
            hex!("185e4fe905cba7bd85e4c2dc3d117d8d"),
        );
        check(
            &b"a".repeat(31),
            hex!("57044f8c9033783e"),
            hex!("0befcb31badade87abb8272b1a9ad699"),
        );
        check(
            &b"a".repeat(32),
            hex!("a2dcd938c277ab47"),
            hex!("fe375d85e89e0dfec6726d52172ca3d0"),
        );
        check(
            &b"a".repeat(33),
            hex!("f51724ec03f2ca0a"),
            hex!("a9fca051291b6cb38be8858b4d41e297"),
        );
        check(
            &b"a".repeat(1023),
            hex!("2b4af0765b12765b"),
            hex!("77a174cb71fbd0e2b4b04bcfacbda089"),
        );
        check(
            &b"a".repeat(1024),
            hex!("26bf2f5d60118bd9"),
            hex!("7a54abe04af82d60fb298c3cbd195bcb"),
        );
        check(
            &b"a".repeat(1025),
            hex!("786516a80a0c9fb0"),
            hex!("248e921520e53909caf14fd73937306c"),
        );
        check(
            &b"a".repeat(2047),
            hex!("b536b231c9fa79f8"),
            hex!("e9dd368ce313df411194558362381f13"),
        );
        check(
            &b"a".repeat(2048),
            hex!("0e2f59636fc3bf03"),
            hex!("52c4ddde452a19ba63b1c4da6f9068b9"),
        );
        check(
            &b"a".repeat(2049),
            hex!("aa20435b3886fe67"),
            hex!("f6cbc7e6126f58de4f013668adf1916e"),
        );
        check(
            &b"a".repeat(32767),
            hex!("ce82c8ca160ffc0f"),
            hex!("92694c773ce65ab6f56d5eac4637eccf"),
        );
        check(
            &b"a".repeat(32768),
            hex!("27f8ef643b0d118d"),
            hex!("7b136bd911e4b734286ef2be501f2c3c"),
        );
        check(
            &b"a".repeat(32769),
            hex!("0f6043b716ad533e"),
            hex!("538bc70a3c44f587fe0520b9f6e6887e"),
        );
        check(
            &b"a".repeat(1048576),
            hex!("a4477e87e9f55853"),
            hex!("f8acfa3ac31cfeea047f7b115b03bef5"),
        );
        check(
            &b"a".repeat(16777215),
            hex!("fce61c9ee7d13958"),
            hex!("a00d9823cd389fe1309f54f6e23ad863"),
        );
        check(
            &b"a".repeat(16777216),
            hex!("de9359204d2ecb26"),
            hex!("8278dd9d67c76d9f9a3c5386ef92298c"),
        );
        check(
            &b"a".repeat(16777217),
            hex!("13ae3f7a2d2255b8"),
            hex!("4f45bbc707cbf301094b6f7a9950e945"),
        );
        check(
            &b"a".repeat(33554432),
            hex!("faca46f856e9b45f"),
            hex!("a621c2457c0012e64f3fdae9e7e1870c"),
        );
        check(
            &b"abc".repeat(1),
            hex!("d4d7b9f6bd4fbfcf"),
            hex!("883c3d4b97a61976ffcf232308cba5a5"),
        );
        check(
            &b"abc".repeat(500),
            hex!("d4cf26ddefd5c01a"),
            hex!("8824a260c53c66a36c9260a62cb83aa1"),
        );
    }

    #[test]
    fn reject_tampering() {
        for etm in [false, true] {
            for alg in [
                &Algorithm::<8>(etm) as &dyn MacAlgorithm,
                &Algorithm::<16>(etm),
            ] {
                let mac = alg.make_mac(b"abcdefghijklmnop");
                let mut tag = vec![0; mac.mac_len()];
                let mut packet = *b"\x00\x00\x00\x0c\x06hello123456";
                mac.compute(0x10203041, &packet, &mut tag);
                assert!(mac.verify(0x10203041, &packet, &tag));
                assert!(!mac.verify(0x10203040, &packet, &tag));
                assert!(!mac.verify(0x10203041, &packet, &tag[1..]));
                packet[5] ^= 1;
                assert!(!mac.verify(0x10203041, &packet, &tag));
                packet[5] ^= 1;
                tag[0] ^= 1;
                assert!(!mac.verify(0x10203041, &packet, &tag));
            }
        }
    }
}
