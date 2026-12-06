# Panelless

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
![Python](https://img.shields.io/badge/python-3.9%2B-blue)
![Platform](https://img.shields.io/badge/platform-Windows%20%7C%20Linux%20%7C%20macOS-lightgrey)

**A server control panel without a panel.**
Manage a Linux server from your desktop using only SSH/SFTP. Nothing is installed on the server, and it keeps
working when your hosting panel (FASTPANEL, cPanel, ...) is down, expired, or unreachable.

![Dashboard](docs/dashboard.png)

## Why Panelless?

Hosting panels are convenient until they stop working: a license server is down, the panel crashes, or you
simply cannot log in - while your sites are still running and clients are waiting. Panelless gives you the
everyday panel features straight over SSH, so you are never locked out of your own server.

## Features

| Page | What you can do |
|------|-----------------|
| **Dashboard** | CPU, memory, disk, load and service status - live |
| **Sites & Files** | Add an existing domain as a basic static Nginx site with its own restricted Linux account, browse files, edit code (syntax colors, line numbers, find), preview common images (JPEG/PNG/WebP etc.) and play videos in-app (muted). **Upload files or whole folders**, **select several items and zip them**, **download files or folders** (folders as ZIP), extract ZIPs, rename / delete |
| **Users** | List, create and delete users, change password, lock / unlock, shell, sudo |
| **Services** | Start, stop, restart, reload, enable / disable, view service logs |
| **Databases** | MySQL / MariaDB: create / drop databases, users, grants, `.sql` backup download |
| **Cron Jobs** | View and edit any user's crontab |
| **Firewall** | UFW rules + Fail2ban banned IPs (unban) |
| **SSL** | Check certificate expiry for all sites |
| **Logs** | Tail and filter log files, live follow |
| **Terminal** | Interactive SSH terminal with PTY support (for example `nano`, `top`, and interactive commands) |

Dark and light themes, adjustable editor font.

<p>
  <img src="docs/files.png" width="49%" />
  <img src="docs/users.png" width="49%" />
</p>
<p>
  <img src="docs/databases.png" width="49%" />
  <img src="docs/firewall.png" width="49%" />
</p>

## Install

### Windows (.exe)
Download `Panelless-Setup.exe` from the [Releases](../../releases) page and run it to install Panelless
for your Windows user account. You can also download `Panelless.exe` to run the portable version without
installing it. Windows SmartScreen may warn about an unsigned app - choose *More info → Run anyway*.
The first 30 days are free and do not require an activation code. After that, enter a valid activation code
to continue using the app.

### From source (any OS)
```bash
git clone https://github.com/<your-username>/panelless.git
cd panelless
pip install -r requirements.txt
python panelless.py
```
Requires Python 3.9+ with Tk (included in the official Windows and macOS installers; on Debian/Ubuntu install
`python3-tk`).

### Build the .exe yourself
Install [Inno Setup 6](https://jrsoftware.org/isinfo.php), then run `build_exe.bat` to build both the portable
executable and `dist/Panelless-Setup.exe`.

The command-line workflow is also available. Before distributing a licensed build, generate its signing keys once:
```powershell
python license_admin.py init --private-key "$env:USERPROFILE\.panelless-licensing\signing-key.pem"
```
Keep the encrypted private key and its passphrase offline and out of the repository. The command writes only
the public key to `license_public_key.py`; commit that public key before building. Build with `build_exe.bat`
or push a tag such as `v1.0.0` to let GitHub Actions build and publish the app.

After the 30-day trial, the app shows a device ID on its activation screen. Run `python license_admin.py`, then
enter that device ID and the license duration in days. The activation code is printed in the terminal. The
script uses the encrypted private key at
`~/.panelless-licensing/signing-key.pem` (on Windows, under your user profile). The first time, it asks for the
key passphrase and saves it encrypted with Windows DPAPI for your Windows account; later runs do not ask again.
On other operating systems, it asks for the passphrase each time.
To choose a different key location or save the code to a file, use the command-line options:
```powershell
python license_admin.py issue --private-key "$env:USERPROFILE\.panelless-licensing\signing-key.pem" --machine-id DEVICE_ID --days 30
```
Send the resulting activation code to the user. The app verifies the Ed25519 signature locally, binds the code
to that device, and blocks use after expiry. No activation server or network request is used.

## Login and permissions

- Best: log in as `root` (password or SSH key).
- A normal user works too. With **passwordless sudo**, file access and admin pages use it automatically.
  Without sudo, commands run as that user, so only what that user is allowed to do will work.
- Your password is **never saved**. Only host, port, user, key path, theme and font size are kept in
  `~/.panelless.json`.

## Important notes

- Offline activation codes are signed and device-bound, and the app detects basic system-clock rollback. No
  offline scheme can fully prevent an administrator from patching the app, restoring system state, or changing
  the clock; use online server-side verification if strong revocation or anti-tamper enforcement is required.
- The app starts a 30-day offline trial on first launch. Trial state is saved in the current user's home
  directory and checks for basic system-clock rollback. As with any offline trial, deleting or restoring local
  application state can reset it. Do not ship the signing private key with the app.
- Website creation currently targets the standard Ubuntu/Debian Nginx layout. The domain must already be
  registered and its DNS must be pointed to the server manually. It creates a restricted Linux account and
  static Nginx site; PHP-FPM, databases, and SSL certificates are not provisioned by this action.
- Changes are applied directly to the operating system. A hosting panel keeps its own database and will not
  know about users or databases created or removed with Panelless.
- Edited files are backed up on the server in `~/panelless_backups`, outside the web root.
- Destructive actions (delete user / database) require typing the name to confirm.
- Use it only on servers you own or are authorized to administer.
- Not affiliated with FASTPANEL, cPanel or any other hosting panel vendor.

See [SECURITY.md](SECURITY.md) for how secrets are handled and how to report a vulnerability.

## Contributing

Issues and pull requests are welcome. Please open an issue first for larger changes, and never post real IP
addresses, passwords or domains in issues.

## Support

If Panelless saved you time, you can support its development: **https://paypal.me/MahmoudOsama657**

## License

[MIT](LICENSE)
