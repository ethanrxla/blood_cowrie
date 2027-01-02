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

The build and identity test start no listeners. The supplied settings leave SSH,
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

## Review checks

The identity test also checks the programs declared in `inventory.py`. It
exercises discovery, package ownership, bare invocation, a common option and
an invalid option. It checks the virtual network, PCI bus and CPU accounting
through the same framed shell that handles commands.

```sh
python3 blood/profiles/cloud/test_identity.py "$HOME/bc-cloud/out" --compare-debian
python3 blood/profiles/cloud/test_keys.py "$HOME/bc-cloud/out"
```

The first command needs a local `debian:13-slim` image. It compares paths,
exit status and the first invalid-option diagnostic for programs present
there. The reference container is read-only with networking disabled. Set
`DOCKER=docker.exe` for Docker Desktop from WSL.

The second command uses temporary host keys and a disposable loopback
listener on an ephemeral port. It compares the public material offered by
SSH with the files presented to the guest. It does not authenticate.
The bridge sends the worker only the public algorithm and encoded key,
without comments. An unconfigured bridge generates only an Ed25519 key.

The shell simulates common arguments. It never runs the guest's Python,
starts services or installs packages on the host. Python support here is
limited to printing literal strings and integers. The guest NIC uses
192.0.2.20 even behind a relay. On a public server, set GUEST_ADDRESS to the
address visitors connect to when building, so the guest reports the same one.
Do not commit that address. The identity test expects the default. Transport logs retain the actual endpoints.
