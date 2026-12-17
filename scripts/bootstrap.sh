#!/usr/bin/env bash
{
    # 管道只传脚本。整个安装过程放在一个复合命令里，收到末尾的 } 才执行。
    set -euo pipefail
    umask 077

    fail() {
        echo "$1" >&2
        exit 1
    }

    (( EUID == 0 )) || fail '请用 root 或 sudo bash 执行。'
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
8cebcf2a2cddff7c3fc33f425641a945a1466918766cced3f73ba1ea9dcf635d  compose.yaml
fb19316513f8c6c44025f6a4bdb4edf0575875ab346456534a2cafdbb8373ebd  scripts/install.sh
803e9514c65ef8779ffd224e9475de6836224c6ce0b0e68833b7cdcc94bd48b9  scripts/dashboard.py
5b79ccf218df897be1dc9ac5cbf8f477f7a782d9cea2446762705c0c34f36663  scripts/backup.sh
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
c5261f07784e46a6da5462e89245bd5b70461c1131fd0b4934a3dc57bff90d03  install_agent.py
SUMS
            python3 -I install_agent.py "$@"
            ;;
        *) fail '请选择 dashboard 或 agent。' ;;
    esac
    exit 0
}
