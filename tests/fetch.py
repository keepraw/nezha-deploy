"""联网准备临时测试机所需的官方二进制，不访问 Docker daemon。"""
import hashlib
import io
import json
from pathlib import Path
import platform
import re
import sys
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts import install_agent as agent

DASHBOARD = {
    "amd64": "e8b4742c4babd3494e3c22a226e328407a749f80f55bf155e2073b3dcade25dd",
    "arm64": "412f7e50257741a0fb6d85df80757d5b8eb628f5861ed1b1c8faa93aed0ef59d",
}


def verify_manifest():
    image = re.search(r"image: ghcr.io/nezhahq/nezha:(\S+)", (ROOT / "compose.yaml").read_text())[1]
    version, pinned = image.split("@")
    token = json.loads(agent.fetch("https://ghcr.io/token?service=ghcr.io&scope=repository:nezhahq/nezha:pull"))["token"]
    req = urllib.request.Request("https://ghcr.io/v2/nezhahq/nezha/manifests/" + version,
                                 headers={"Accept": "application/vnd.oci.image.index.v1+json",
                                          "Authorization": "Bearer " + token})
    with urllib.request.urlopen(req, timeout=30) as response:
        body = response.read()
    if "sha256:" + hashlib.sha256(body).hexdigest() != pinned:
        raise SystemExit("GHCR 索引摘要与 Compose 不同。")
    platforms = {m["platform"]["architecture"] for m in json.loads(body)["manifests"]
                 if m["platform"]["os"] == "linux"}
    if not set(DASHBOARD) <= platforms:
        raise SystemExit("缺少目标架构。")
    print("GHCR", version, pinned, sorted(platforms))


def binaries(out, arch):
    name = f"dashboard-linux-{arch}"
    archive = agent.fetch(f"https://github.com/nezhahq/nezha/releases/download/v2.12.1/{name}.zip")
    if hashlib.sha256(archive).hexdigest() != DASHBOARD[arch]:
        raise SystemExit("Dashboard ZIP 摘要不符。")
    with zipfile.ZipFile(io.BytesIO(archive)) as z:
        app = z.read(name)
    for filename, data in (("dashboard", app), ("nezha-agent", agent.download(agent.DEFAULT, arch))):
        target = out / filename
        with target.open("xb") as f:
            f.write(data)
        target.chmod(0o700)
        print(filename, arch, "ZIP 校验通过")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("用法: python3 tests/fetch.py <空的临时目录>")
    verify_manifest()
    binaries(Path(sys.argv[1]), {"x86_64": "amd64", "aarch64": "arm64"}[platform.machine()])
