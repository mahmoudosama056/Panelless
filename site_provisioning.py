"""Safe input validation and remote setup scripts for basic Ubuntu/Debian websites."""

import re
import shlex

DOMAIN_LABEL_PATTERN = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")
USERNAME_PATTERN = re.compile(r"^[a-z_][a-z0-9_-]{0,31}$")


class SiteSetupError(ValueError):
    """Raised when a website identity is invalid."""


def validate_site_identity(domain, username):
    if not isinstance(domain, str) or not isinstance(username, str):
        raise SiteSetupError("Domain and Linux username must be text.")

    domain = domain.strip()
    if domain.endswith("."):
        domain = domain[:-1]
    try:
        domain = domain.encode("idna").decode("ascii").lower()
    except UnicodeError as error:
        raise SiteSetupError("Enter a valid domain name.") from error

    labels = domain.split(".")
    if (len(domain) > 253 or len(labels) < 2
            or any(len(label) > 63 or not DOMAIN_LABEL_PATTERN.fullmatch(label) for label in labels)
            or len(labels[-1]) < 2 or not labels[-1][0].isalpha()
            or not any(character.isalpha() for character in labels[-1])):
        raise SiteSetupError("Enter a valid fully qualified domain name.")

    username = username.strip()
    if not USERNAME_PATTERN.fullmatch(username) or username == "root":
        raise SiteSetupError("Use a valid, non-root Linux username (lowercase letters, digits, _ or -).")

    return domain, username


def build_site_setup_script(domain, username):
    domain, username = validate_site_identity(domain, username)
    home = f"/var/www/{username}"
    site_root = f"{home}/data/www/{domain}"
    available = f"/etc/nginx/sites-available/{domain}.conf"
    enabled = f"/etc/nginx/sites-enabled/{domain}.conf"
    site_config = f"""    server_name {domain};
    root {site_root};
    index index.html index.htm;

    location / {{
        try_files $uri $uri/ =404;
    }}

    location ^~ /.well-known/acme-challenge/ {{
        allow all;
    }}

    location ~ /\\. {{
        deny all;
    }}

    access_log /var/log/nginx/{domain}.access.log;
    error_log /var/log/nginx/{domain}.error.log;
}}
"""
    return f"""set -eu
SITE_USER={shlex.quote(username)}
SITE_HOME={shlex.quote(home)}
ACCOUNT_HOME="$SITE_HOME/data"
SITE_ROOT={shlex.quote(site_root)}
NGINX_AVAILABLE={shlex.quote(available)}
NGINX_ENABLED={shlex.quote(enabled)}
TEMP_CONFIG=
CREATED_USER=0
CREATED_CONFIG=0
CREATED_LINK=0
NGINX_CHANGED=0

cleanup_on_failure() {{
    result=$?
    if [ "$result" -ne 0 ]; then
        if [ "$CREATED_LINK" -eq 1 ] && ! rm -f -- "$NGINX_ENABLED"; then
            printf '%s\\n' "Rollback warning: could not remove $NGINX_ENABLED" >&2
        fi
        if [ "$CREATED_CONFIG" -eq 1 ] && ! rm -f -- "$NGINX_AVAILABLE"; then
            printf '%s\\n' "Rollback warning: could not remove $NGINX_AVAILABLE" >&2
        fi
        if [ -n "$TEMP_CONFIG" ] && ! rm -f -- "$TEMP_CONFIG"; then
            printf '%s\\n' "Rollback warning: could not remove temporary Nginx config $TEMP_CONFIG" >&2
        fi
        if [ "$CREATED_USER" -eq 1 ] && ! userdel --remove "$SITE_USER"; then
            printf '%s\\n' "Rollback warning: could not remove the newly-created account $SITE_USER" >&2
        fi
        if [ "$CREATED_USER" -eq 1 ]; then
            rm -rf -- "$SITE_HOME"
        fi
        if [ "$NGINX_CHANGED" -eq 1 ]; then
            if ! nginx -t || ! systemctl reload nginx; then
                printf '%s\\n' "Rollback warning: Nginx could not be reloaded with the previous configuration." >&2
            fi
        fi
    fi
    exit "$result"
}}
trap cleanup_on_failure EXIT

if [ "$(id -u)" -ne 0 ]; then
    echo "Website setup requires root or sudo privileges." >&2
    exit 1
fi
for tool in nginx useradd userdel install mktemp systemctl getent grep runuser; do
    if ! command -v "$tool" >/dev/null 2>&1; then
        echo "Required command is not installed: $tool" >&2
        exit 1
    fi
done
if [ ! -x /bin/bash ]; then
    echo "The shell /bin/bash is not available." >&2
    exit 1
fi
if ! getent group www-data >/dev/null; then
    echo "The www-data group is missing; this setup supports the standard Ubuntu/Debian Nginx layout." >&2
    exit 1
fi
if ! getent passwd www-data >/dev/null; then
    echo "The www-data account is missing; this setup supports the standard Ubuntu/Debian Nginx layout." >&2
    exit 1
fi
if [ ! -d /etc/nginx ]; then
    echo "Nginx configuration directory /etc/nginx is missing; install Nginx first." >&2
    exit 1
fi
if ! nginx -t; then
    echo "Existing Nginx configuration is invalid; fix it before adding a website." >&2
    exit 1
fi
for directory in /var/www /etc/nginx/sites-available /etc/nginx/sites-enabled; do
    if [ ! -d "$directory" ]; then
        install -d --owner root --group root --mode 0755 "$directory"
    fi
    if [ ! -x "$directory" ]; then
        echo "Required directory is inaccessible: $directory" >&2
        exit 1
    fi
done
if ! nginx -T 2>/dev/null | grep -Eq '^[[:space:]]*include[[:space:]]+/etc/nginx/sites-enabled/'; then
    if [ ! -d /etc/nginx/conf.d ] || ! nginx -T 2>/dev/null | grep -Eq '^[[:space:]]*include[[:space:]]+/etc/nginx/conf\\.d/\\*\\.conf'; then
        echo "Nginx does not load /etc/nginx/sites-enabled or /etc/nginx/conf.d; add 'include /etc/nginx/sites-enabled/*;' to the http block." >&2
        exit 1
    fi
    printf '%s\\n' 'include /etc/nginx/sites-enabled/*;' > /etc/nginx/conf.d/panelless-sites.conf
    chmod 0644 /etc/nginx/conf.d/panelless-sites.conf
    if ! nginx -t; then
        rm -f /etc/nginx/conf.d/panelless-sites.conf
        echo "Could not enable /etc/nginx/sites-enabled in Nginx." >&2
        exit 1
    fi
fi
if ! nginx -T 2>&1 | grep -Eq '^[[:space:]]*user[[:space:]]+www-data[[:space:]]*;'; then
    echo "Nginx must run workers as www-data for isolated site permissions." >&2
    exit 1
fi
if ! runuser -u www-data -- test -x /var/www; then
    echo "The Nginx www-data account cannot access /var/www." >&2
    exit 1
fi
if getent passwd "$SITE_USER" >/dev/null; then
    echo "Linux user already exists: $SITE_USER" >&2
    exit 1
fi
if [ -e "$SITE_HOME" ] || [ -e "$NGINX_AVAILABLE" ] || [ -e "$NGINX_ENABLED" ] || [ -L "$NGINX_ENABLED" ]; then
    echo "The account home or an Nginx site configuration already exists." >&2
    exit 1
fi

install -d --owner root --group root --mode 0755 "$SITE_HOME"
useradd --create-home --home-dir "$ACCOUNT_HOME" --shell /bin/bash --user-group "$SITE_USER"
CREATED_USER=1
chown "$SITE_USER:www-data" "$SITE_HOME" "$ACCOUNT_HOME"
chmod 2710 "$SITE_HOME" "$ACCOUNT_HOME"
install -d --owner "$SITE_USER" --group www-data --mode 2710 "$ACCOUNT_HOME/www"
install -d --owner "$SITE_USER" --group www-data --mode 2750 "$SITE_ROOT"

TEMP_CONFIG=$(mktemp /etc/nginx/sites-available/.panelless-XXXXXX)
# Panels such as FASTPANEL listen on specific IPs (listen 1.2.3.4:80). Nginx prefers those over a
# wildcard "listen 80", so the new site must listen on the same addresses to be reachable.
LISTEN_ADDRS=$(nginx -T 2>/dev/null \\
    | sed -n 's/^[[:space:]]*listen[[:space:]]\\{{1,\\}}\\([^;[:space:]]*:80\\)\\([[:space:];].*\\)\\{{0,1\\}}$/\\1/p' \\
    | grep -Ev '^(\\*|0\\.0\\.0\\.0|\\[::\\]):80$' | sort -u || true)
{{
    echo 'server {{'
    echo '    listen 80;'
    echo '    listen [::]:80;'
    for addr in $LISTEN_ADDRS; do
        printf '    listen %s;\\n' "$addr"
    done
}} > "$TEMP_CONFIG"
cat >> "$TEMP_CONFIG" <<'PANELLESS_NGINX_CONFIG'
{site_config}PANELLESS_NGINX_CONFIG
chown root:root "$TEMP_CONFIG"
chmod 0644 "$TEMP_CONFIG"
mv -- "$TEMP_CONFIG" "$NGINX_AVAILABLE"
TEMP_CONFIG=
CREATED_CONFIG=1
ln -s -- "$NGINX_AVAILABLE" "$NGINX_ENABLED"
CREATED_LINK=1
NGINX_CHANGED=1
nginx -t
if ! nginx -T 2>/dev/null | grep -Fq "server_name {domain};"; then
    echo "Nginx did not load $NGINX_ENABLED; check which sites-enabled files nginx.conf includes." >&2
    exit 1
fi
systemctl reload nginx
trap - EXIT
printf 'Website created: %s\\nLinux user: %s\\nDocument root: %s\\n' {shlex.quote(domain)} "$SITE_USER" "$SITE_ROOT"
"""


def build_site_delete_script(domain, username, delete_user=False):
    """Remove a website created by build_site_setup_script, optionally with its Linux account."""
    domain, username = validate_site_identity(domain, username)
    home = f"/var/www/{username}"
    site_root = f"{home}/data/www/{domain}"
    available = f"/etc/nginx/sites-available/{domain}.conf"
    enabled = f"/etc/nginx/sites-enabled/{domain}.conf"
    return f"""set -eu
SITE_USER={shlex.quote(username)}
SITE_HOME={shlex.quote(home)}
ACCOUNT_HOME="$SITE_HOME/data"
SITE_ROOT={shlex.quote(site_root)}
NGINX_AVAILABLE={shlex.quote(available)}
NGINX_ENABLED={shlex.quote(enabled)}
DELETE_USER={1 if delete_user else 0}
if [ ! -e "$NGINX_AVAILABLE" ] && [ -f {shlex.quote(available[:-5])} ]; then
    NGINX_AVAILABLE={shlex.quote(available[:-5])}
    NGINX_ENABLED={shlex.quote(enabled[:-5])}
fi

if [ "$(id -u)" -ne 0 ]; then
    echo "Deleting a website requires root or sudo privileges." >&2
    exit 1
fi
if [ ! -f "$NGINX_AVAILABLE" ] || ! grep -Fqx "    root $SITE_ROOT;" "$NGINX_AVAILABLE"; then
    echo "No Panelless-created Nginx site for this domain and user was found; nothing was deleted." >&2
    exit 1
fi
USER_EXISTS=0
if getent passwd "$SITE_USER" >/dev/null; then
    USER_EXISTS=1
fi
if [ "$DELETE_USER" -eq 1 ]; then
    if [ "$USER_EXISTS" -eq 1 ] && ! getent passwd "$SITE_USER" | cut -d: -f6 | grep -Eqx "$SITE_HOME(/data)?"; then
        echo "The account $SITE_USER does not use $ACCOUNT_HOME as its home; it was not created by Panelless." >&2
        exit 1
    fi
    OTHERS=$(find "$SITE_HOME/data/www" -mindepth 1 -maxdepth 1 ! -path "$SITE_ROOT" 2>/dev/null | head -n 1)
    if [ -n "$OTHERS" ]; then
        echo "The account $SITE_USER has other sites; delete them first or keep the account." >&2
        exit 1
    fi
fi

BACKUP=$(mktemp)
cp -- "$NGINX_AVAILABLE" "$BACKUP"
rm -f -- "$NGINX_ENABLED" "$NGINX_AVAILABLE"
if ! nginx -t; then
    cp -- "$BACKUP" "$NGINX_AVAILABLE"
    ln -sf -- "$NGINX_AVAILABLE" "$NGINX_ENABLED"
    rm -f -- "$BACKUP"
    echo "Nginx configuration became invalid; the site configuration was restored." >&2
    exit 1
fi
rm -f -- "$BACKUP"
systemctl reload nginx

if [ "$DELETE_USER" -eq 1 ]; then
    if [ "$USER_EXISTS" -eq 1 ]; then
        pkill -KILL -u "$SITE_USER" || true
        userdel --remove "$SITE_USER" 2>/dev/null || userdel "$SITE_USER"
    fi
    rm -rf -- "$SITE_HOME"
    printf 'Website deleted: %s\nLinux user and files deleted: %s\n' {shlex.quote(domain)} "$SITE_USER"
else
    rm -rf -- "$SITE_ROOT"
    printf 'Website deleted: %s\nLinux user kept: %s\n' {shlex.quote(domain)} "$SITE_USER"
fi
"""
