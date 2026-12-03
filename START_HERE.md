# Start here — X-ONU-SFPP Dashboard

Use this guide for the dashboard container on Unraid or Docker. The host needs
network access to an ONT running compatible 8311 community firmware with its
JSON metrics endpoint enabled. The default endpoint is
`https://192.168.11.1/cgi-bin/luci/8311/metrics`.

## First install

1. Start with core telemetry. On Unraid, search **Apps** for **X-ONU-SFPP
   Dashboard** and review **ONT Metrics URL**, **WebUI Port**, and **Appdata**.
   The default host port is `8766` and the default appdata path is
   `/mnt/user/appdata/x-onu-dashboard`. Leave **Enable Advanced SSH Telemetry**
   off initially. On a Docker host, use the [basic Docker
   example](README.md#docker-installation).
2. Start the container and open `http://HOST-IP:8766`, or the port you chose.
   Check that the Dashboard shows current optical levels and a PON state. If
   the dashboard opens but the ONT is offline, check the host's access to the
   exact `ONT_URL` and review the container logs. The [configuration
   reference](docs/configuration.md#core-telemetry) explains the ONT TLS
   settings.
3. Keep the dashboard on a trusted network. For HTTPS sign-in or a reverse
   proxy, use the [dashboard authentication
   settings](docs/configuration.md#dashboard-authentication).

If the host already reaches the ONT, continue directly with the dashboard.
The [UCG Fiber helper](docs/ucg-fiber-ont-management.md) is only for installations
that need persistent ONT management access through that gateway.

## Add optional advanced telemetry

Set `SSH_ENABLED=true` and confirm `SSH_HOST`, `SSH_PORT`, and `SSH_USER` match
the ONT. Choose password authentication or a dedicated ONT RSA key.

- **Password.** Set `SSH_PASSWORD` and leave `SSH_KEY_FILE` empty.
- **RSA key.** Authorize the matching public key on the ONT for `SSH_USER`.
  Keep the private key on the Docker host in a persistent location. Mount it
  read-only and set `SSH_KEY_FILE` to the **container path**, for example
  `/run/secrets/ont_id_rsa`. Ensure UID 99 can read the file. Use
  `SSH_KEY_PASSPHRASE` for an encrypted key. This setting is available in v3.10.0
  and later. The [Unraid walkthrough](docs/ont-rsa-setup.md) starts with key
  creation and walks through the first telemetry check. For Docker CLI, see
  the [Docker example](README.md#advanced-ssh-telemetry).

After applying the settings, open **Advanced** and confirm that current SSH
telemetry appears. Preserve `/data/ssh_known_hosts` across updates. If the ONT
host key changes unexpectedly, verify the device before changing its trusted
key. See [SSH Host Key
Verification](docs/configuration.md#ssh-host-key-verification).

## Existing installation

Follow [Upgrade and Rollback](docs/upgrading.md#before-you-update). Keep the
current `/data` mapping, network, port, and authentication settings while
updating the image. Switch to RSA separately if you want to change how the
dashboard authenticates to the ONT.
