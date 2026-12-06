import unittest

from site_provisioning import SiteSetupError, build_site_setup_script, validate_site_identity


class SiteProvisioningTests(unittest.TestCase):
    def test_normalizes_domain_and_accepts_a_separate_linux_user(self):
        self.assertEqual(
            validate_site_identity("  Example.COM. ", "example_user"),
            ("example.com", "example_user"),
        )

    def test_rejects_malformed_domains_and_privileged_or_unsafe_usernames(self):
        for domain in ("example", "example..com", "-bad.example", "bad.example-"):
            with self.subTest(domain=domain), self.assertRaises(SiteSetupError):
                validate_site_identity(domain, "siteuser")

        for username in ("root", "SiteUser", "bad;user", "a" * 33):
            with self.subTest(username=username), self.assertRaises(SiteSetupError):
                validate_site_identity("example.com", username)

    def test_site_script_creates_bash_account_and_standard_nginx_site(self):
        script = build_site_setup_script("example.com", "siteuser")

        self.assertIn("--home-dir \"$ACCOUNT_HOME\" --shell /bin/bash --user-group", script)
        self.assertIn('ACCOUNT_HOME="$SITE_HOME/data"', script)
        self.assertNotIn("usermod --append --groups www-data", script)
        self.assertIn('chmod 2710 "$SITE_HOME" "$ACCOUNT_HOME"', script)
        self.assertIn("--mode 2710", script)
        self.assertIn("runuser -u www-data -- test -x /var/www", script)
        self.assertIn("Nginx must run workers as www-data", script)
        self.assertIn("/var/www/siteuser/data/www/example.com", script)
        self.assertIn("nginx -t", script)
        self.assertIn("systemctl reload nginx", script)
        self.assertIn("trap cleanup_on_failure EXIT", script)
        self.assertNotIn("apt-get", script)
        self.assertNotIn("certbot", script)
        self.assertNotIn("CREATE DATABASE", script)


if __name__ == "__main__":
    unittest.main()
