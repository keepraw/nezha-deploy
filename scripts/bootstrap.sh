#!/usr/bin/env bash
{
    # 管道只传脚本。整个安装过程放在一个复合命令里，收到末尾的 } 才执行。
    set -euo pipefail
    umask 077

    fail() {
        echo "$1" >&2
        exit 1
    }

    (( EUID == 0 )) || fail '请在 root 交互终端按 DEPLOY.md 执行安装命令。'
    exec </dev/tty || fail '无法打开控制终端，请在交互式终端执行。'
    python3 -I -c 'import sys; sys.exit(sys.version_info < (3, 9))' || fail '需要 Python 3.9+。'
    [[ -f /etc/debian_version && -d /run/systemd/system ]] || fail '需要 Debian/Ubuntu 和 systemd。'

    raw=https://raw.githubusercontent.com/keepraw/nezha-deploy/main
    case ${1:-} in
        dashboard)
            [[ $# == 1 ]] || fail '主控安装不接受额外参数。'
            dest=/opt/nezha-deploy
            [[ ! -e $dest && ! -L $dest ]] || fail '已有 /opt/nezha-deploy，请按 DEPLOY.md 升级或恢复。'
            work=$(mktemp -d /opt/.nezha-deploy.XXXXXXXX)
            trap 'rm -rf -- "$work"' EXIT
            echo '正在下载主控项目并核对安装文件…'
            GIT_TERMINAL_PROMPT=0 GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null \
                git -c fetch.fsckObjects=true -c http.sslVerify=true clone --quiet --single-branch --branch main \
                https://github.com/keepraw/nezha-deploy.git "$work/repo" 2>/dev/null ||
                fail 'Git 下载失败，请检查 Git、网络和仓库公开状态。'
            cd "$work/repo"
            # 与本入口一起更新。禁止拼接不同修订的部署文件。
            sha256sum --check --status <<'SUMS' || fail '主控文件校验失败，未安装。'
9516111539b84a60b2909807a4ea037358817aa73b4e8686fedcac84b21b675c  .env.example
a76a2778e5bca622a1eb25073859a4c0b28f142011c36990ed5871d9dafea238  compose.yaml
fb19316513f8c6c44025f6a4bdb4edf0575875ab346456534a2cafdbb8373ebd  scripts/install.sh
ecf26b1ed22496f276e40fbf556392cfd30d304cc392f9923509b88f72ddd80a  scripts/dashboard.py
a3fa3afe6bf11b3f6ee97cd6c08943b36780392e04bfe9d0e9cb38184ea45821  scripts/backup.sh
SUMS
            mv -nT -- "$work/repo" "$dest"
            [[ ! -e $work/repo ]] || fail '目标目录已存在，拒绝覆盖。'
            cd "$dest"
            bash scripts/install.sh --publish
            ;;
        agent)
            shift
            work=$(mktemp -d)
            trap 'rm -rf -- "$work"' EXIT
            cd "$work"
            echo '正在下载节点安装器…'
            curl -qfsSL --proto '=https' "$raw/scripts/install_agent.py" -o install_agent.py ||
                fail '节点安装器下载失败。'
            sha256sum --check --status <<'SUMS' || fail '节点安装器校验失败，未安装。'
7b9e2c6360dfab48db95b4faa35219f0005deafe7caada9f1210490458f05704  install_agent.py
SUMS
            python3 -I install_agent.py "$@"
            ;;
        *) fail '请选择 dashboard 或 agent。' ;;
    esac
    exit 0
}
