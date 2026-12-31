# Debian cloud profile

Build this optional profile on Linux x86-64 from the repository root. Use Blood
0.0.26, Clang, Python 3.11 or newer, Bash and a Rust toolchain supporting
edition 2024. Use a fresh output directory outside the checkout.

```sh
bash blood/profiles/cloud/build.sh "$HOME/bc-cloud/out"
python3 blood/profiles/cloud/test_identity.py "$HOME/bc-cloud/out"
```

The build produces `sensor` (the full Blood worker with the guest files
embedded), `cowrie-bridge` (the SSH transport) and `site.toml`. For offline
archive dependencies, set BLOOD_SOURCE to the absolute path of a matching
Blood source tree containing pkg/tar and pkg/zip. Other locked dependencies
must already be cached for an offline build.

No listener starts during the build or test. The supplied settings leave SSH,
Telnet, Discord and model inference off. The operator supplies authentication,
host keys, event storage and listener settings separately. Keep the profile
and sensor together. Changing guest identity requires rebuilding.

The build stages engine sources in a temporary directory. It uses the full
image generator for file metadata, process listings and command responses.
A single simulated boot time eight days and three hours before the build
anchors uptime and logs. The guest uses documentation addresses and invented
credentials. Files under bait are inert filesystem examples. Never execute
them or copy them into the host filesystem.

The simulated package inventory and service output cover a small web stack.
They represent a fixed subset of installed packages and running services.
