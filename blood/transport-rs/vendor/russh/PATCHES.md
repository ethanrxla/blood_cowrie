# Local russh 0.67.1 patch

Source is the crates.io archive (SHA-256
`40833aaf5f9a97e05238fc541e7439389c61588b5b9249bc74bf93e13821b50f`).
The bridge pins this copy through its Cargo manifest and lockfile.

- `LICENSE` adds the Apache 2.0 license text declared by the crate. The
  archive includes source notices but no separate license file.
- `src/mac/mod.rs` registers four OpenSSH UMAC names for AES-CTR/CBC builds.
- `src/mac/umac.rs` implements [RFC 4418](https://www.rfc-editor.org/rfc/inline-errata/rfc4418.html)
  with the existing RustCrypto AES and subtle dependencies. The SSH sequence
  number becomes an eight-byte big-endian nonce. The existing packet layer
  selects plaintext or ciphertext according to the EtM flag.
- `PATCHES.md` records the delta. Upstream public test fixtures are unchanged.

Run from `blood/transport-rs` to exercise the dependency's unit tests separately
from the bridge tests.

```sh
cargo test --release --locked --manifest-path vendor/russh/Cargo.toml --no-default-features --features ring,cipher-aes-ctr,hash-sha1,key-rsa,key-ecdsa,kex-ecdh,cipher-aes-gcm,flate2,kex-mlkem,kex-sntrup --lib mac::umac
```

The appendix publishes 64-bit tags and the first 96 bits of 128-bit tags.
Full tags and extra boundary cases use GNU Nettle 3.9.1, with the appendix
key and nonce reset for each input. The 32 MiB case uses the RFC erratum.
