"""在临时目录跑真实的 Bash 管道、控制终端与安装器。PATH 不含宿主服务命令。"""
import errno
import fcntl
import hashlib
import os
from pathlib import Path
import secrets
import select
import shutil
import signal
import subprocess
import sys
import tempfile
import termios
import unittest

ROOT = Path(__file__).resolve().parents[1]
URL = "https://raw.githubusercontent.com/keepraw/nezha-deploy/main/scripts/bootstrap.sh"
HOST = "monitor.example.org"

# 仅在临时副本的 __main__ 入口前替换回环 API 和官方制品，保留实际交互和配置流程。
API = '''
# Simulate the image UID in an unprivileged test directory.
DASHBOARD_ID = os.getuid()
def check_id():
    pass
def mock_chown(path, uid, gid):
    assert path == ROOT / "data" and uid == gid == DASHBOARD_ID
os.chown = mock_chown
current = "admin"
def check_port():
    pass

def request(path, body=None, token=None, port=8160):
    global current
    if path == "login":
        if body["username"] != "admin" or body["password"] != current:
            raise SystemExit("拒绝登录")
        return {"token": "fixture"}
    if path == "profile":
        if body:
            if body["original_password"] != current or os.environ["CASE"] == "deny":
                raise SystemExit("拒绝改密")
            current = body["new_password"]
            return
        return {"id": 1, "role": 0}
    if path == "setting" and token:
        if current == "admin":
            raise SystemExit("尚未改密")
        return {"config": {"dashboard_host": "monitor.example.org", "install_host": "monitor.example.org:443",
                "tls": os.environ["CASE"] != "drift", "web_real_ip_header": "nz-realip",
                "agent_real_ip_header": "nz-realip"}}
'''
BINARY = '''
def download(version, arch):
    return b"#!/bin/sh\\necho nezha-agent version 2.5.2\\n"
'''
COMMANDS = r'''#!/bin/bash
set -eu
cmd=${0##*/}
echo "$cmd $*" >> "$HOME/calls"
case $cmd:$1 in
    curl:*)
        if [[ $* == *bootstrap.sh ]]; then
            case $CASE in
                missing) exit 22 ;;
                short) head -n -1 "$HOME/bootstrap.sh" ;;
                *) cat "$HOME/bootstrap.sh" ;;
            esac
        else
            [[ $CASE != fetch ]] || exit 18
            cp "$HOME/repo/scripts/install_agent.py" install_agent.py
            if [[ $CASE == corrupt ]]; then echo "#" >> install_agent.py; fi
        fi ;;
    git:*)
        [[ $CASE != fetch ]] || exit 128
        cp -r "$HOME/repo" "${!#}"
        if [[ $CASE == corrupt ]]; then echo "#" >> "${!#}/compose.yaml"; fi ;;
    docker:context) echo unix:///var/run/docker.sock ;;
    docker:ps) if [[ $CASE == existing ]]; then echo container; fi ;;
    docker:compose)
        if [[ " $* " == *" up "* ]]; then
            echo fixture > data/config.yaml
            echo fixture > data/sqlite.db
        fi ;;
    caddy:adapt)
        if [[ $CASE == routed ]]; then echo '{"dial":"localhost:8160"}'; else echo '{}'; fi ;;
    caddy:validate) [[ $CASE != invalid ]] ;;
    systemctl:reload) [[ $CASE != reload ]] ;;
    systemctl:show)
        unit=$HOME/etc/systemd/system/nezha-agent.service
        if [[ -f $unit || $CASE == foreign ]]; then
            echo LoadState=loaded
            echo "FragmentPath=$unit"
        else
            echo LoadState=not-found
            echo FragmentPath=
        fi
        echo DropInPaths=
        echo ActiveState=inactive ;;
esac
'''


def controlling_terminal():
    os.setsid()
    fcntl.ioctl(0, termios.TIOCSCTTY, 0)


class Bootstrap(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.project = self.root / "opt/nezha-deploy"
        self.agent = self.root / "opt/nezha-agent"
        self.site = self.root / "etc/caddy/sites/nezha-deploy.caddy"
        self.unit = self.root / "etc/systemd/system/nezha-agent.service"
        self.calls = self.root / "calls"
        self.secret = secrets.token_hex(16)
        self.prompts = [("域名: ", HOST), ("字节): ", self.secret), ("再次输入: ", self.secret)]
        tools = self.root / "bin"
        for path in (tools, self.site.parent, self.unit.parent, self.project.parent,
                     self.root / "run/systemd/system", self.root / "repo/scripts"):
            path.mkdir(parents=True)
        (self.root / "etc/caddy/Caddyfile").write_text("import sites/*.caddy\n")
        (self.root / "etc/debian_version").touch()
        for name in ("bash", "sh", "cat", "cp", "head", "dirname", "mktemp", "mv", "rm", "sha256sum"):
            (tools / name).symlink_to(shutil.which(name))
        (tools / "python3").symlink_to(sys.executable)
        for name in ("git", "curl", "systemctl", "caddy", "docker"):
            (tools / name).write_text(COMMANDS)
            (tools / name).chmod(0o700)

        def relocate(src):
            for path in ("/etc/", "/opt/", "/run/systemd/", "/run/nezha-"):
                src = src.replace(path, str(self.root) + path)
            return src

        for db in ("passwd", "group"):
            (self.root / "etc" / db).touch()
        launch = relocate((ROOT / "scripts/bootstrap.sh").read_text()).replace("EUID == 0", "1 == 1")
        for name in (".env.example", "compose.yaml", "scripts/install.sh", "scripts/backup.sh",
                     "scripts/dashboard.py", "scripts/install_agent.py"):
            source = (ROOT / name).read_text()
            digest = hashlib.sha256(source.encode()).hexdigest()
            self.assertIn(digest + "  " + name.replace("scripts/install_agent.py", "install_agent.py"), launch)
            copy = relocate(source).replace("if os.geteuid() or ", "if ")
            stub = BINARY if name.endswith("install_agent.py") else API
            copy = copy.replace('if __name__ == "__main__":', stub + '\nif __name__ == "__main__":')
            (self.root / "repo" / name).write_text(copy)
            launch = launch.replace(digest, hashlib.sha256(copy.encode()).hexdigest())
        (self.root / "bootstrap.sh").write_text(launch)

    def pipe(self, mode, prompts=(), case="", success=False):
        command = f"(set -o pipefail; curl -qfsSL --proto '=https' {URL} | bash -s -- {mode})"
        if mode in ("dashboard", "agent"):
            self.assertIn(command, (ROOT / "README.md").read_text())
            self.assertIn(command, (ROOT / "DEPLOY.md").read_text())
        if mode.startswith("agent"):
            self.assertIn(command, (ROOT / "docs/AGENT.md").read_text())
        master, slave = os.openpty()
        env = dict(PATH=str(self.root / "bin"), HOME=str(self.root), TMPDIR=str(self.root), CASE=case)
        with subprocess.Popen(["bash", "-c", command], cwd=self.root, env=env, preexec_fn=controlling_terminal,
                              stdin=slave, stdout=slave, stderr=slave) as proc:
            os.close(slave)
            received = bytearray()
            remaining = list(prompts)
            offset = 0
            try:
                while True:
                    self.assertTrue(select.select([master], [], [], 8)[0], "管道或提示超时")
                    try:
                        block = os.read(master, 4096)
                    except OSError as exc:
                        if exc.errno == errno.EIO:
                            break
                        raise
                    if not block:
                        break
                    received.extend(block)
                    if remaining and remaining[0][0].encode() in received[offset:]:
                        offset = len(received)  # 重试时只匹配新提示。
                        _, value = remaining.pop(0)
                        if value != HOST:
                            self.assertFalse(termios.tcgetattr(master)[3] & termios.ECHO)
                        os.write(master, b"\x04" if value is None else (value + "\n").encode())
                code = proc.wait(timeout=5)
            finally:
                os.close(master)
                if proc.poll() is None:
                    os.killpg(proc.pid, signal.SIGKILL)
        sensitive = {self.secret} | {value for _, value in prompts if value and value != HOST}
        calls = self.calls.read_text()
        for value in sensitive:
            self.assertFalse(value.encode() in received or value in calls)
        self.assertFalse(b"Traceback" in received)
        self.assertEqual(len(remaining), 0)
        self.assertEqual(code == 0, success, case)
        return received.decode()

    def test_failed_or_truncated_pipe(self):
        for case in ("missing", "short", "fetch", "corrupt"):
            for mode in ("dashboard", "agent"):
                with self.subTest(case=case, mode=mode):
                    self.pipe(mode, case=case)
                    self.assertFalse(self.project.exists() or self.agent.exists())
        self.assertNotIn("docker", self.calls.read_text())
        self.assertNotIn("systemctl", self.calls.read_text())

    def test_no_control_terminal(self):
        run = subprocess.run(["bash", "-s", "--", "dashboard"], start_new_session=True,
                             input=(self.root / "bootstrap.sh").read_bytes(), capture_output=True,
                             env=dict(PATH=str(self.root / "bin"), HOME=str(self.root), CASE=""))
        self.assertNotEqual(run.returncode, 0)
        self.assertFalse(self.calls.exists())

    def test_dashboard(self):
        self.pipe("dashboard", self.prompts, success=True)
        self.assertIn(HOST + " {", self.site.read_text())
        self.assertIn("NZ_DASHBOARDHOST=" + HOST, (self.project / ".env").read_text())
        self.assertFalse(self.secret in (self.project / ".env").read_text())
        calls = self.calls.read_text()
        self.assertLess(calls.index("caddy validate"), calls.index("systemctl reload caddy"))
        db = self.project / "data/sqlite.db"
        db.write_text("preserve")
        self.pipe("dashboard")
        self.assertEqual(db.read_text(), "preserve")
        self.assertEqual(self.calls.read_text().count("git -c "), 1)

    def test_refuse_existing(self):
        self.site.write_text("foreign")
        self.pipe("dashboard")
        self.assertEqual(self.site.read_text(), "foreign")
        self.assertFalse((self.project / ".env").exists())

    def test_refuse_existing_container(self):
        self.pipe("dashboard", case="existing")
        self.assertFalse((self.project / ".env").exists())

    def test_refuse_published_port(self):
        self.pipe("dashboard", self.prompts[:1], case="routed")
        self.assertFalse((self.project / ".env").exists())

    def test_refuse_mismatch(self):
        output = self.pipe("dashboard", self.prompts[:2] + [
            ("再次输入: ", secrets.token_hex(16)), ("字节): ", None)])
        self.assertIn("两次输入的密码不一致", output)
        self.assertFalse((self.project / ".env").exists())
        self.assertFalse((self.project / "data").exists())
        self.assertNotIn("up -d", self.calls.read_text())
        self.assertFalse(self.site.exists())

    def test_eleven_character_password(self):
        password, confirm = self.prompts[1][0], self.prompts[2][0]
        minimum = secrets.token_hex(6)[:11]
        output = self.pipe("dashboard", self.prompts[:1] + [
            (password, minimum[:-1]), (password, minimum[:9] + "密"),
            (password, minimum), (confirm, minimum)], success=True)
        self.assertEqual(output.count("密码太短，至少需要 11 个字符"), 2)
        self.assertEqual(output.count(confirm), 1)
        self.assertTrue(self.site.exists())

    def test_retry_password(self):
        password, confirm = self.prompts[1][0], self.prompts[2][0]
        minimum = secrets.token_hex(6)[:11]
        maximum = secrets.token_hex(36)
        output = self.pipe("dashboard", self.prompts[:1] + [
            (password, ""), (password, minimum[:-1]), (password, maximum[:-2] + "密"),
            (password, minimum), (confirm, self.secret),
            (password, maximum), (confirm, maximum)], success=True)
        for reason in ("密码不能为空", "密码太短", "密码太长", "两次输入的密码不一致"):
            self.assertEqual(output.count(reason), 1)
        self.assertEqual(output.count(confirm), 2)
        self.assertEqual(output.count("Dashboard 域名"), 1)
        self.assertEqual(self.calls.read_text().count("up -d"), 1)
        self.assertTrue(self.site.exists())

    def test_password_failure(self):
        self.pipe("dashboard", self.prompts, case="deny")
        self.assertFalse(self.site.exists())
        self.assertIn("stop dashboard", self.calls.read_text())
        self.assertNotIn("reload caddy", self.calls.read_text())

    def test_effective_settings(self):
        self.pipe("dashboard", self.prompts, case="drift")
        self.assertFalse(self.site.exists())
        self.assertNotIn("reload caddy", self.calls.read_text())

    def test_validate_failure(self):
        self.pipe("dashboard", self.prompts, case="invalid")
        self.assertFalse(self.site.exists())
        self.assertNotIn("reload caddy", self.calls.read_text())

    def test_reload_failure(self):
        self.pipe("dashboard", self.prompts, case="reload")
        self.assertFalse(self.site.exists())
        self.assertTrue((self.project / "data/sqlite.db").exists())
        self.assertEqual(self.calls.read_text().count("reload caddy"), 2)

    def test_agent(self):
        self.pipe("agent", [("不含端口): ", HOST), ("连接密钥: ", self.secret)], success=True)
        env = self.agent / ".env"
        saved = env.read_text()
        self.assertTrue("NZ_CLIENT_SECRET=" + self.secret in saved and "NZ_SERVER=" + HOST + ":443" in saved)
        self.assertTrue("NZ_DISABLE_COMMAND_EXECUTE=true" in saved)
        self.assertIn("DynamicUser=yes", self.unit.read_text())
        env.write_text(saved.replace("NZ_DISABLE_COMMAND_EXECUTE=true", "NZ_DISABLE_COMMAND_EXECUTE=false"))
        before = env.read_bytes()
        self.pipe("agent", success=True)
        self.pipe("agent upgrade --version v2.5.2", success=True)
        self.assertTrue(env.read_bytes() == before)
        self.assertNotIn("docker", self.calls.read_text())
        self.unit.write_text("foreign")
        self.pipe("agent")
        self.assertEqual(self.unit.read_text(), "foreign")
        self.assertTrue(env.read_bytes() == before)

    def test_refuse_foreign_unit(self):
        self.pipe("agent", case="foreign")
        self.assertFalse(self.unit.exists() or self.agent.exists())
