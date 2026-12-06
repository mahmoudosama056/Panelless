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
Panelless is completely free and open source: no trial, no activation code, no limits.

### From source (any OS)
```bash
git clone https://github.com/mahmoudosama056/Panelless.git
cd Panelless
pip install -r requirements.txt
python panelless.py
```
Requires Python 3.9+ with Tk (included in the official Windows and macOS installers; on Debian/Ubuntu install
`python3-tk`).

### Build the .exe yourself
Install [Inno Setup 6](https://jrsoftware.org/isinfo.php), then run `build_exe.bat` to build both the portable
executable and `dist/Panelless-Setup.exe`.

To publish a release, push a tag such as `v2.0.0`; GitHub Actions builds both files and attaches them
to the release.

## Login and permissions

- Best: log in as `root` (password or SSH key).
- A normal user works too. With **passwordless sudo**, file access and admin pages use it automatically.
  Without sudo, commands run as that user, so only what that user is allowed to do will work.
- Your password is **never saved**. Only host, port, user, key path, theme and font size are kept in
  `~/.panelless.json`.

## Important notes

- Website creation currently targets the standard Ubuntu/Debian Nginx layout. The domain must already be
  registered and its DNS must be pointed to the server manually. It creates a Linux account (`/bin/bash`, home `/var/www/<user>/data`) and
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
