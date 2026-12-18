"""本地离线测试。Docker CLI 只做 config，systemctl 和网络下载用替身。"""
import contextlib
import hashlib
import http.client
import io
import json
import os
from pathlib import Path
import secrets
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import live
from test_bootstrap import Bootstrap
from scripts import dashboard as dash, install_agent as agent


class Check(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.env = self.root / ".env"
        for f in (".env.example", "compose.yaml"):
            shutil.copyfile(ROOT / f, self.root / f)
        self.safe = dict(PATH=os.environ["PATH"], HOME=tmp.name,
                         DOCKER_HOST=f"unix://{tmp.name}/no-docker.sock")

    def init(self):
        with patch("builtins.input", return_value="test.example.org"):
            with patch.object(dash.os, "chown") as chown:
                dash.init(self.root)
                chown.assert_called_once_with(self.root / "data", 10816, 10816)

    def run_tool(self, *args):
        return subprocess.check_output(args, env=self.safe, cwd=self.root, stderr=subprocess.PIPE)

    def test_init(self):
        self.init()
        before = self.env.read_bytes()
        self.assertEqual(0o600, self.env.stat().st_mode & 0o777)
        self.assertEqual(0o700, (self.root / "data").stat().st_mode & 0o777)
        self.assertIn(b"NZ_INSTALLHOST=test.example.org:443", before)
        settings = dict(row.split(b"=", 1) for row in before.splitlines() if row.startswith(b"NZ_"))
        self.assertEqual(len(settings[b"NZ_JWTSECRETKEY"]), 64)
        with self.assertRaises(SystemExit):
            self.init()
        self.assertTrue(before == self.env.read_bytes())
        self.env.unlink()
        (self.root / "data/sqlite.db").touch()
        with self.assertRaises(SystemExit):
            self.init()
        self.assertFalse(self.env.exists())

    def test_reject_injection(self):
        for name in ("a.test:80", "https://x.org", "*.example.com", "a.org {", "a.org\nb.org", "a..org"):
            with self.assertRaises(SystemExit):
                dash.domain(name)
        self.init()
        with self.env.open("a") as f:
            f.write("NZ_INSTALLHOST=other.example.org:443\n")
        with self.assertRaises(SystemExit):
            dash.site_config(self.env)

    def test_bootstrap_csrf(self):
        def response(data, cookie=False):
            r = io.BytesIO(json.dumps(dict(success=True, data=data)).encode())
            r.status = 200
            r.headers = http.client.HTTPMessage()
            r.headers.add_header("Set-Cookie", "nz-jwt=unused; HttpOnly; Path=/")
            if cookie:
                r.headers.add_header("Set-Cookie", "nz-csrf=signed.test; Path=/; SameSite=Strict")
            return r

        with patch("http.client.HTTPConnection") as connection:
            client = connection.return_value
            client.getresponse.side_effect = [response({"token": "first"}, True),
                                              response({"id": 1, "role": 0}), response(None),
                                              response({"token": "next"}, True), response({"id": 1, "role": 0})]
            dash.change_password(secrets.token_hex(16))
            method, path, _, headers = client.request.call_args_list[2].args
            self.assertEqual((method, path), ("POST", "/api/v1/profile"))
            self.assertEqual(headers["Cookie"], "nz-csrf=signed.test")
            self.assertEqual(headers["X-CSRF-Token"], "signed.test")
            self.assertEqual(headers["Authorization"], "Bearer first")
            self.assertEqual(client.request.call_args.args[3]["Authorization"], "Bearer next")
            client.getresponse.side_effect = [response({"token": "first"})]
            with self.assertRaises(SystemExit):
                dash.change_password(secrets.token_hex(16))

    def test_publish_requires_initial_admin(self):
        with patch.object(dash, "request") as request:
            with self.assertRaises(SystemExit):
                dash.verify_admin("admin", "admin")
            request.assert_not_called()
            for profile in ({"id": 2, "role": 0}, {"id": 1, "role": 1}):
                request.side_effect = [{}, profile]
                with self.assertRaises(SystemExit):
                    dash.verify_admin("other", secrets.token_hex(16))

    def test_busy_dashboard_port(self):
        with patch.object(dash.socket, "socket") as socket:
            probe = socket.return_value.__enter__.return_value
            probe.bind.side_effect = OSError
            with self.assertRaises(SystemExit):
                dash.check_port()
            probe.bind.assert_called_once_with(("127.0.0.1", 8160))

    def test_manual_site_requires_password_change(self):
        self.init()
        for name in ("config.yaml", "sqlite.db"):
            (self.root / "data" / name).touch()
        main = self.root / "Caddyfile"
        main.write_text("import sites/*.caddy\n")
        site = self.root / "sites/nezha-deploy.caddy"
        site.parent.mkdir()
        with patch.object(dash, "ROOT", self.root), patch.object(dash, "MAIN", main), \
                patch.object(dash, "SITE", site), patch.object(dash, "request") as request, \
                patch("builtins.input", return_value=""), patch("getpass.getpass", return_value="admin"):
            with self.assertRaises(SystemExit):
                dash.site()
            request.assert_not_called()
            self.assertFalse(site.exists())
            request.side_effect = [{}, {"id": 2, "role": 0}]
            with self.assertRaises(SystemExit):
                dash.change_password(secrets.token_hex(16))
            self.assertEqual(request.call_count, 2)  # 登录和读取身份，未提交改密。

    def test_live_caddy_config(self):
        live.proxy_config(self.root)
        self.run_tool("caddy", "validate", "--config", "Caddyfile")

    def test_refuse_legacy_data(self):
        self.init()
        with patch.object(dash, "DASHBOARD_ID", os.getuid() + 1), self.assertRaises(SystemExit):
            dash.check_data(self.root)
        with patch.object(dash.pwd, "getpwuid", return_value=object()), self.assertRaises(SystemExit):
            dash.check_id()

    def test_compose(self):
        self.init()
        self.run_tool("docker", "compose", "config", "--quiet")
        spec = json.loads(self.run_tool("docker", "compose", "config", "--format", "json"))
        self.assertEqual(spec["name"], "nezha-deploy")
        self.assertEqual(list(spec["services"]), ["dashboard"])
        srv = spec["services"]["dashboard"]
        self.assertRegex(srv["image"], r"^ghcr.io/nezhahq/nezha:v2\.12\.1@sha256:[0-9a-f]{64}$")
        self.assertEqual(srv["user"], "10816:10816")
        self.assertEqual(srv["entrypoint"], ["/dashboard/app"])
        self.assertEqual(srv["restart"], "unless-stopped")
        self.assertFalse({"privileged", "container_name", "network_mode"} & srv.keys())
        self.assertEqual(list(spec["networks"]), ["default"])
        port, = srv["ports"]
        self.assertEqual((port["host_ip"], str(port["published"]), port["target"]), ("127.0.0.1", "8160", 8008))
        volume, = srv["volumes"]
        self.assertEqual((volume["source"], volume["target"]), (str(self.root / "data"), "/dashboard/data"))
        self.assertEqual(srv["logging"]["options"], {"max-size": "10m", "max-file": "3"})
        self.assertEqual(srv["environment"]["NZ_DASHBOARDHOST"], "test.example.org")

    def test_site(self):
        self.init()
        (self.root / "sites").mkdir()
        site = self.root / "sites/nezha-deploy.caddy"
        (self.root / "Caddyfile").write_text("import sites/*.caddy\n")
        config = dash.site_config(self.env)
        with patch.object(dash, "SITE", site), patch.object(dash, "MAIN", self.root / "Caddyfile"), \
                patch.object(subprocess, "run") as run:
            site.write_text("# another project\n")
            with self.assertRaises(SystemExit):
                dash.publish(config)
            self.assertEqual(site.read_text(), "# another project\n")
            site.unlink()
            dash.publish(config)
            self.assertEqual([c.args[0][1] for c in run.call_args_list], ["validate", "reload"])
            run.side_effect = subprocess.CalledProcessError(1, "validate")
            with self.assertRaises(subprocess.CalledProcessError):
                dash.publish("bad config")
            self.assertEqual(site.read_text(), config)
            run.reset_mock()
            run.side_effect = [None, subprocess.CalledProcessError(1, "reload"), None, None]
            with self.assertRaises(subprocess.CalledProcessError):
                dash.publish(config)
            self.assertEqual(site.read_text(), config)
            self.assertEqual([c.args[0][1] for c in run.call_args_list],
                             ["validate", "reload", "validate", "reload"])
        self.run_tool("caddy", "validate", "--config", "Caddyfile")
        spec = json.loads(self.run_tool("caddy", "adapt", "--config", "Caddyfile"))
        server, = spec["apps"]["http"]["servers"].values()
        grpc, web = server["routes"][0]["handle"][0]["routes"]
        self.assertEqual(grpc["match"][0]["path"], ["/proto.NezhaService/*"])
        self.assertIn("h2c", grpc["handle"][0]["transport"]["versions"])
        self.assertNotIn("match", web)
        for route in (grpc, web):
            proxy = route["handle"][0]
            self.assertEqual(proxy["upstreams"], [{"dial": "127.0.0.1:8160"}])
            self.assertEqual(proxy["headers"]["request"]["set"], {"Nz-Realip": ["{http.request.remote.host}"]})

    def test_agent_checksums(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("nezha-agent", b"fixture")
        archive = buf.getvalue()
        digest = hashlib.sha256(archive).hexdigest()
        for arch in agent.PIN:
            name = f"nezha-agent_linux_{arch}.zip"
            release = dict(tag_name=agent.DEFAULT, draft=False, prerelease=False,
                           assets=[dict(name=name, digest="sha256:" + digest)])
            checks = f"{digest} {name}\n".encode()
            with patch.dict(agent.PIN, {arch: digest}):
                with patch.object(agent, "fetch", side_effect=[json.dumps(release), checks, archive]):
                    self.assertEqual(agent.download(agent.DEFAULT, arch), b"fixture")
                for sums, data in ((checks * 2, archive), (b"", archive), (checks, archive + b"!")):
                    with patch.object(agent, "fetch", side_effect=[json.dumps(release), sums, data]):
                        with self.assertRaises(SystemExit):
                            agent.download(agent.DEFAULT, arch)
            release["prerelease"] = True
            with patch.object(agent, "fetch", return_value=json.dumps(release)), self.assertRaises(SystemExit):
                agent.download(agent.DEFAULT, arch)
        for tag in ("latest", "v2.5.2-rc1", "v2.4.0"):
            with self.assertRaises(SystemExit):
                agent.download(tag, "amd64")

    def test_agent_install_upgrade(self):
        root = self.root / "agent"
        service = self.root / "nezha-agent.service"
        key = secrets.token_hex(16)
        output = io.StringIO()
        with patch.object(agent, "ROOT", root), patch.object(agent, "LEGACY", self.root / "legacy"), \
                patch.object(agent, "SERVICE", service), \
                patch.object(agent, "download", side_effect=[b"one", b"two"]), \
                patch.object(subprocess, "check_output", return_value="nezha-agent version 2.5.2"), \
                patch.object(subprocess, "run") as run, patch("builtins.input", return_value="test.example.org"), \
                patch("getpass.getpass", return_value=key) as prompt, contextlib.redirect_stdout(output):
            run.return_value.stdout = "LoadState=not-found\nActiveState=inactive\nFragmentPath=\nDropInPaths=\n"
            agent.install(agent.DEFAULT)
            env = root / ".env"
            saved = env.read_text()
            self.assertEqual(env.stat().st_mode & 0o777, 0o600)
            self.assertTrue(all(f"{k}={v}\n" in saved for k, v in agent.POLICY.items()))
            self.assertEqual((root / "data/empty.yml").read_text(), "{}\n")
            self.assertIn("DynamicUser=yes", service.read_text())
            self.assertIn("User=nezha-agent", service.read_text())
            self.assertNotIn(key, output.getvalue() + service.read_text() + str(run.call_args_list))
            env.write_text(saved.replace("NZ_DISABLE_COMMAND_EXECUTE=true", "NZ_DISABLE_COMMAND_EXECUTE=false"))
            saved = env.read_bytes()
            run.return_value.stdout = f"LoadState=loaded\nFragmentPath={service}\nDropInPaths=\n"
            agent.maintain("upgrade", agent.DEFAULT)
            self.assertEqual(prompt.call_count, 1)
            self.assertTrue(env.read_bytes() == saved)
            self.assertEqual((root / "nezha-agent").read_bytes(), b"two")
            env.unlink()
            with self.assertRaises(SystemExit):
                agent.install(agent.DEFAULT)

    def test_agent_uninstall_preserves_identity(self):
        root = self.root / "agent"
        data = root / "data"
        data.mkdir(parents=True)
        (data / "empty.yml").write_bytes(b"{}\n")
        (root / "nezha-agent").write_bytes(b"fixture")
        for path, mode in ((root, 0o755), (data, 0o755), (data / "empty.yml", 0o444),
                           (root / "nezha-agent", 0o755)):
            path.chmod(mode)
        identity = root / ".env"
        identity.write_text("identity fixture\n")
        service = self.root / "nezha-agent.service"
        service.write_text("foreign service\n")
        with patch.object(agent, "ROOT", root), patch.object(agent, "SERVICE", service), \
                patch.object(subprocess, "run") as run, contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises(SystemExit):
                agent.maintain("uninstall", agent.DEFAULT)
            run.assert_not_called()
            service.write_text(agent.UNIT)
            data.chmod(0o775)
            with self.assertRaises(SystemExit):
                agent.maintain("uninstall", agent.DEFAULT)
            run.assert_not_called()
            data.chmod(0o755)
            run.return_value.returncode = 0
            self.assertEqual(agent.maintain("status", agent.DEFAULT), 0)
            agent.maintain("uninstall", agent.DEFAULT)
            self.assertEqual(list(root.iterdir()), [identity])
            self.assertEqual(identity.read_text(), "identity fixture\n")
            self.assertFalse(service.exists())

    def test_restored_agent_config(self):
        self.env.write_text((ROOT / "agent/.env.example").read_text()
                            .replace("NZ_CLIENT_SECRET=\n", "NZ_CLIENT_SECRET=" + secrets.token_hex(16) + "\n")
                            .replace("NZ_UUID=\n", "NZ_UUID=" + str(agent.uuid.uuid4()) + "\n"))
        self.env.chmod(0o600)
        original = self.env.read_bytes()
        agent.config(self.env)
        self.assertTrue(original == self.env.read_bytes())
        self.env.chmod(0o644)
        with self.assertRaises(SystemExit):
            agent.config(self.env)

    def test_cold_restore(self):
        self.init()
        data = self.root / "data"
        (data / "config.yaml").write_text("site_name: test\n")
        (data / "tsdb").mkdir()
        (data / "tsdb/sample").write_bytes(b"history")
        with contextlib.closing(sqlite3.connect(data / "sqlite.db")) as db:
            db.executescript("CREATE TABLE example (v TEXT); INSERT INTO example VALUES ('ok');")
        dest = self.root / "backups"
        script = self.root / "scripts/backup.sh"
        script.parent.mkdir()
        script.write_text((ROOT / "scripts/backup.sh").read_text()
                          .replace("/var/backups/nezha-deploy", str(dest))
                          .replace("/opt/nezha-deploy", str(self.root))
                          .replace("$EUID == 0", "1 == 1"))
        mock = self.root / "docker"
        mock.write_text('#!/bin/sh\necho "$*" >> calls\nif [ "$2" = ps ]; then echo dashboard; fi\n')
        mock.chmod(0o700)
        self.safe["PATH"] = str(self.root) + ":/usr/bin:/bin"
        self.run_tool("bash", str(script))
        self.assertEqual((self.root / "calls").read_text().splitlines()[-2:], ["compose stop dashboard", "compose start dashboard"])
        archive, = dest.glob("*.tar.gz")
        fail = self.root / "tar"
        fail.write_text("#!/bin/sh\nexit 1\n")
        fail.chmod(0o700)
        with self.assertRaises(subprocess.CalledProcessError):
            self.run_tool("bash", str(script))
        self.assertEqual((self.root / "calls").read_text().splitlines()[-1], "compose start dashboard")
        self.assertEqual(len(list(dest.glob("*.sha256"))), 1)
        fail.unlink()
        self.assertEqual(archive.stat().st_mode & 0o777, 0o600)
        self.run_tool("sha256sum", "-c", str(archive) + ".sha256")
        out = self.root / "restored"
        out.mkdir()
        self.run_tool("tar", "-xzkf", str(archive), "-C", str(out))
        for name in (".env", "data/config.yaml", "data/tsdb/sample", "data/sqlite.db"):
            self.assertTrue((out / name).read_bytes() == (self.root / name).read_bytes())
        with contextlib.closing(sqlite3.connect(out / "data/sqlite.db")) as db:
            self.assertEqual(db.execute("pragma integrity_check").fetchone(), ("ok",))
            self.assertEqual(db.execute("select * from example").fetchone(), ("ok",))


if __name__ == "__main__":
    unittest.main(verbosity=2)
