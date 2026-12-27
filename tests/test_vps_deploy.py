"""Tests for VPS deployment artifacts and path overrides (no network, no VPS)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEPLOY = ROOT / "deploy" / "vps"


class PathOverrideTests(unittest.TestCase):
    def _import_local_env(self, env_extra: dict[str, str]) -> dict[str, str]:
        env = {
            k: v
            for k, v in os.environ.items()
            if not k.startswith("PHILOSOPHY_")
        }
        env.update(env_extra)
        code = textwrap.dedent(
            """
            import json, sys
            sys.path.insert(0, %r)
            import local_env
            print(json.dumps({
                "ROOT": str(local_env.ROOT),
                "RUNTIME": str(local_env.RUNTIME),
                "HERMES_HOME": str(local_env.HERMES_HOME),
                "HERMES_CHECKOUT": str(local_env.HERMES_CHECKOUT),
                "SECRETS_DIR": str(local_env.SECRETS_DIR),
                "ENV_FILE": str(local_env.ENV_FILE),
                "HERMES_BIN": str(local_env.HERMES_BIN),
            }))
            """
            % str(ROOT / "scripts")
        )
        proc = subprocess.run(
            [sys.executable, "-c", code],
            env=env,
            capture_output=True,
            text=True,
            check=True,
        )
        return json.loads(proc.stdout)

    def test_defaults_unchanged_when_no_overrides(self) -> None:
        out = self._import_local_env({})
        self.assertEqual(Path(out["ROOT"]), ROOT)
        self.assertEqual(Path(out["RUNTIME"]), ROOT / "runtime")
        self.assertEqual(Path(out["HERMES_HOME"]), ROOT / "runtime" / "hermes-home")
        self.assertEqual(Path(out["SECRETS_DIR"]), ROOT / "runtime" / "secrets")
        self.assertEqual(Path(out["HERMES_BIN"]), ROOT / "runtime" / "hermes-agent" / ".hermes" / "bin" / "hermes")

    def test_vps_overrides_apply_to_all_derived_paths(self) -> None:
        out = self._import_local_env(
            {
                "PHILOSOPHY_RUNTIME": "/opt/hermes-philosophy/runtime",
                "PHILOSOPHY_HERMES_HOME": "/srv/hermes-philosophy/home",
                "PHILOSOPHY_HERMES_CHECKOUT": "/opt/hermes-philosophy/runtime/hermes-agent",
                "PHILOSOPHY_SECRETS_DIR": "/srv/hermes-philosophy/secrets",
            }
        )
        self.assertEqual(out["RUNTIME"], "/opt/hermes-philosophy/runtime")
        self.assertEqual(out["HERMES_HOME"], "/srv/hermes-philosophy/home")
        self.assertEqual(out["HERMES_CHECKOUT"], "/opt/hermes-philosophy/runtime/hermes-agent")
        self.assertEqual(out["SECRETS_DIR"], "/srv/hermes-philosophy/secrets")
        self.assertEqual(out["ENV_FILE"], "/srv/hermes-philosophy/home/.env")
        self.assertEqual(out["HERMES_BIN"], "/opt/hermes-philosophy/runtime/hermes-agent/.hermes/bin/hermes")


class LauncherOverrideTests(unittest.TestCase):
    def test_hermes_local_uses_overridden_checkout_and_home(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            checkout = tmp_path / "fake-hermes"
            bin_dir = checkout / ".hermes" / "bin"
            bin_dir.mkdir(parents=True)
            fake = bin_dir / "hermes"
            fake.write_text("#!/bin/sh\nprintf 'HOME=%s ARGS=%s\\n' \"$HERMES_HOME\" \"$*\"\n", encoding="utf-8")
            fake.chmod(0o755)
            env = {k: v for k, v in os.environ.items() if not k.startswith("PHILOSOPHY_")}
            env["PHILOSOPHY_HERMES_CHECKOUT"] = str(checkout)
            env["PHILOSOPHY_HERMES_HOME"] = "/srv/hermes-philosophy/home"
            proc = subprocess.run(
                [str(ROOT / "scripts" / "hermes-local"), "--version"],
                env=env,
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertEqual(proc.stdout.strip(), "HOME=/srv/hermes-philosophy/home ARGS=--version")


class DeploymentArtifactTests(unittest.TestCase):
    def test_shell_scripts_parse(self) -> None:
        checks = [
            ("bash", ROOT / "scripts" / "install_hermes.sh"),
            ("bash", DEPLOY / "install.sh"),
            ("bash", DEPLOY / "verify.sh"),
            ("sh", ROOT / "scripts" / "hermes-local"),
        ]
        for shell, path in checks:
            with self.subTest(path=path.name):
                proc = subprocess.run([shell, "-n", str(path)], capture_output=True, text=True)
                self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_systemd_unit_has_required_hardening_and_paths(self) -> None:
        unit = (DEPLOY / "hermes-philosophy.service").read_text(encoding="utf-8")
        required = [
            "User=hermes-philosophy",
            "Group=hermes-philosophy",
            "WorkingDirectory=/opt/hermes-philosophy",
            "EnvironmentFile=/etc/default/hermes-philosophy",
            "ExecStart=/opt/hermes-philosophy/scripts/hermes-local gateway run",
            "Restart=on-failure",
            "TimeoutStopSec=90",
            "NoNewPrivileges=true",
            "CapabilityBoundingSet=",
            "PrivateTmp=true",
            "ProtectSystem=strict",
            "ProtectHome=true",
            "ReadWritePaths=/srv/hermes-philosophy /opt/hermes-philosophy/runtime",
            "RestrictAddressFamilies=AF_INET AF_INET6 AF_UNIX",
            "SystemCallFilter=@system-service",
            "WantedBy=multi-user.target",
        ]
        for line in required:
            self.assertIn(line, unit.splitlines())
        active_lines = "\n".join(
            line for line in unit.splitlines() if not line.lstrip().startswith("#")
        ).lower()
        for forbidden in ("9119", "9120", "8642", "dashboard", "webapp"):
            self.assertNotIn(forbidden, active_lines)

    def test_installer_uses_vps_layout_and_does_not_start_service(self) -> None:
        script = (DEPLOY / "install.sh").read_text(encoding="utf-8")
        for needle in (
            'APP_DIR="/opt/hermes-philosophy"',
            'SERVICE_USER="hermes-philosophy"',
            'HERMES_PARENT="/srv/hermes-philosophy"',
            'HERMES_HOME="$HERMES_PARENT/home"',
            'SECRETS_DIR="$HERMES_PARENT/secrets"',
            "PHILOSOPHY_HERMES_HOME=$HERMES_HOME",
            "PHILOSOPHY_SECRETS_DIR=$SECRETS_DIR",
            "scripts/install_hermes.sh",
            "systemctl daemon-reload",
            "sudo hermes-philosophy python3 $APP_DIR/scripts/configure_local.py",
            "sudo systemctl enable --now $UNIT_NAME",
        ):
            self.assertIn(needle, script)
        uncommented = [
            line.strip()
            for line in script.splitlines()
            if line.strip() and not line.lstrip().startswith("#")
        ]
        self.assertFalse(any(line.startswith("systemctl enable") for line in uncommented))
        self.assertFalse(any(line.startswith("systemctl start") for line in uncommented))

    def test_verify_script_checks_ports_permissions_and_setup(self) -> None:
        script = (DEPLOY / "verify.sh").read_text(encoding="utf-8")
        for needle in (
            "9119 9120 8642",
            "NoNewPrivileges=true",
            "ProtectSystem=strict",
            "ProtectHome=true",
            "$HERMES_HOME/.env",
            "600 hermes-philosophy:hermes-philosophy",
            "check_setup.py",
            "systemctl is-active",
            "systemctl is-enabled",
        ):
            self.assertIn(needle, script)

    def test_logrotate_targets_hermes_logs_as_service_user(self) -> None:
        conf = (DEPLOY / "logrotate.conf").read_text(encoding="utf-8")
        self.assertIn("/srv/hermes-philosophy/home/logs/*.log", conf)
        self.assertIn("su hermes-philosophy hermes-philosophy", conf)

    def test_runbook_documents_cutover_and_security(self) -> None:
        doc = (ROOT / "docs" / "VPS_DEPLOYMENT.md").read_text(encoding="utf-8")
        for needle in (
            "Stop the local Mac gateway",
            "https://github.com/curious-data-dev/telegram-philosophy-agent.git",
            "git -C /opt/hermes-philosophy pull --ff-only",
            "sudo systemctl enable --now hermes-philosophy",
            "sudo bash /opt/hermes-philosophy/deploy/vps/verify.sh",
            "/srv/hermes-philosophy/home",
            "/srv/hermes-philosophy/secrets",
            "9119, 9120, or 8642",
            "No secrets in Git",
            "drive.readonly",
        ):
            self.assertIn(needle, doc)

    def test_repo_tracks_no_secrets_or_runtime(self) -> None:
        tracked = subprocess.run(
            ["git", "ls-files"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.splitlines()
        for path in tracked:
            name = Path(path).name
            self.assertFalse(path.startswith("runtime/"), path)
            self.assertFalse(name == ".env" or name.startswith(".env."), path)
            self.assertNotIn("service-account", path, path)


if __name__ == "__main__":
    unittest.main()
