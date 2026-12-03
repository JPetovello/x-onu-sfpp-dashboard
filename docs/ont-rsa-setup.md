# Set up ONT RSA authentication on Unraid

This walkthrough starts with a working X-ONU-SFPP Dashboard on **v3.10.0 or
later** and no SSH key. RSA is optional. You can use the dashboard with core
telemetry alone or keep using an ONT SSH password for advanced telemetry.

The commands that add the public key are for the **root account on compatible
8311 community firmware**. The key location and live RSA telemetry were tested
with 8311 v2.8.3. For other
firmware or a different SSH account, use the firmware's own instructions for
adding a public key. [8311 firmware authentication reference](https://github.com/djGrrr/8311-was-110-firmware-builder#authentication)

## 1. Verify password access first

1. In the Unraid **Docker** tab, edit **X-ONU-SFPP Dashboard**. Enable
   **Advanced SSH Telemetry** and fill in **SSH Host**, **SSH Port**,
   **SSH Username**, and **SSH Password** with the ONT's credentials. Leave
   `SSH_KEY_FILE` unset. For this walkthrough, the SSH username is `root`.
2. Apply the settings, open the dashboard, and wait for **Advanced** to show
   current ONT data. This also gives the dashboard a saved ONT host key. If
   password access fails, check the ONT address and credentials before
   continuing. The [first-run guide](../START_HERE.md) covers core telemetry.
3. Open the **Unraid web terminal**. In the next block, change `ONT_HOST` and
   `ONT_PORT` if your settings differ. Change `APPDATA` if your dashboard's
   **Appdata** host path differs. Keep this terminal open for the later commands.

```bash
ONT_HOST=192.168.11.1
ONT_PORT=22
APPDATA=/mnt/user/appdata/x-onu-dashboard
KEY_DIR=/mnt/user/appdata/x-onu-dashboard-ssh
KNOWN_HOSTS="$APPDATA/ssh_known_hosts"

HOST_ENTRY="$ONT_HOST"
if [ "$ONT_PORT" != 22 ]; then HOST_ENTRY="[$ONT_HOST]:$ONT_PORT"; fi
ssh-keygen -F "$HOST_ENTRY" -f "$KNOWN_HOSTS" >/dev/null &&
  echo 'PASS: dashboard has saved the ONT host key'
```

Continue when you see `PASS`. The later commands require the same host key.
See [SSH Host Key Verification](configuration.md#ssh-host-key-verification)
for how the initial trust is established and how to handle a changed key.

## 2. Create a dedicated key pair

Run this in the same Unraid terminal. At the prompts, enter a passphrase and
save it in your password manager. You will use it again in step 4. The command
requires a new directory, so an existing key with this path is safe from being
overwritten.

```bash
( umask 077
  mkdir -m 0700 "$KEY_DIR" &&
    ssh-keygen -t rsa -b 3072 -C xonu-dashboard -f "$KEY_DIR/id_rsa"
)
```

`id_rsa.pub` is the **public key** you add to the ONT. `id_rsa` is the
**private key**. It stays on Unraid and is the file you mount into the container.
Keep the key directory and any backup that includes it private.

## 3. Authorize the public key on the ONT

Paste the block into the same Unraid terminal. OpenSSH may prompt for your
existing **ONT login password**. The command appends the public key to the
persistent authorization file while retaining any existing entries. Keep using
your existing SSH password if the firmware layout check fails.

```bash
cat "$KEY_DIR/id_rsa.pub" | ssh -F /dev/null -p "$ONT_PORT" \
  -o "UserKnownHostsFile=$KNOWN_HOSTS" -o GlobalKnownHostsFile=/dev/null \
  -o StrictHostKeyChecking=yes -o PubkeyAuthentication=no -o ConnectTimeout=10 \
  "root@$ONT_HOST" '
    set -eu
    umask 077
    cd /root/.ssh
    case "$(pwd -P)" in
      /ptconf/*) ;;
      *) echo "STOP: This firmware uses a different SSH key location." >&2; exit 1 ;;
    esac
    IFS= read -r key
    case "$key" in ssh-rsa\ *) ;; *) echo "STOP: Expected an RSA public key." >&2; exit 1 ;; esac
    entry="no-port-forwarding,no-agent-forwarding,no-X11-forwarding,no-pty $key"
    if [ ! -f authorized_keys ] || ! grep -Fxq "$entry" authorized_keys; then
      printf "\n%s\n" "$entry" >> authorized_keys
    fi
    echo "PASS: public key authorized"
  '
```

## 4. Test the key and give the dashboard read access

Run this in the same Unraid terminal. Enter the **key passphrase** when
prompted. This test uses public-key authentication only. `PASS` confirms the
ONT accepted the key and the private file is owned by the dashboard's runtime
UID 99 and GID 100 with mode `0600`.

```bash
ssh -n -F /dev/null -p "$ONT_PORT" \
  -o "UserKnownHostsFile=$KNOWN_HOSTS" -o GlobalKnownHostsFile=/dev/null \
  -o StrictHostKeyChecking=yes -o IdentitiesOnly=yes -o IdentityAgent=none \
  -o PreferredAuthentications=publickey -o ConnectTimeout=10 \
  -i "$KEY_DIR/id_rsa" "root@$ONT_HOST" 'true' &&
  chmod 0600 "$KEY_DIR/id_rsa" && chown 99:100 "$KEY_DIR/id_rsa" &&
  echo 'PASS: key login works and file permissions are set'
```

## 5. Switch the dashboard to the key

Edit the dashboard container in Unraid. If the template shows the three **SSH
RSA** fields, fill them in as shown below. Use **Advanced View** if you need to
change the ONT SSH address, port, or username.

| Unraid field | Value |
| --- | --- |
| **SSH RSA Private Key File** | `/mnt/user/appdata/x-onu-dashboard-ssh/id_rsa` on Unraid. The template mounts it read-only. |
| **SSH RSA Key Container Path** | `/run/secrets/ont_id_rsa` |
| **SSH RSA Key Passphrase** | The key passphrase from step 2. Docker administrators can inspect this variable. |

Leave **Enable Advanced SSH Telemetry** set to `true`, clear **SSH Password**,
and apply the settings. Open **Advanced** and confirm that the telemetry
timestamp advances.

### If your saved Unraid template has no RSA fields

Image updates keep your saved container settings. You can add these fields
once in **Edit** using **Add another Path, Port, Variable, Label or Device**:

| Type | Unraid settings |
| --- | --- |
| Path | **Host Path** `/mnt/user/appdata/x-onu-dashboard-ssh/id_rsa`, **Container Path** `/run/secrets/ont_id_rsa`, **Access Mode** **Read Only** |
| Variable | **Key** `SSH_KEY_FILE`, **Value** `/run/secrets/ont_id_rsa` |
| Variable | **Key** `SSH_KEY_PASSPHRASE`, **Value** the key passphrase from step 2 |

If **Advanced** fails, check the key paths, file permissions, and passphrase in
the container settings. To restore password authentication, clear or remove
`SSH_KEY_FILE`, remove the passphrase variable and key mount, re-enter the ONT
SSH password, and apply. Keep the current `/data` mapping and saved host key.
