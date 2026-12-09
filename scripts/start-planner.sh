#!/usr/bin/env bash
set -euo pipefail
project_root="$(cd "$(dirname "$0")/.." && pwd)"
cd "$project_root"
run_mode="${1:---production}"
case "$run_mode" in
  --production)
    if [[ ! -f .next/BUILD_ID ]]; then
      echo '请先运行 npm run build 生成生产构建。' >&2
      exit 1
    fi
    web_command=(./node_modules/.bin/next start --hostname 127.0.0.1 --port 3000)
    ;;
  --dev)
    web_command=(./node_modules/.bin/next dev --hostname 127.0.0.1 --port 3000)
    ;;
  *)
    echo '用法：bash scripts/start-planner.sh [--production|--dev]' >&2
    exit 1
    ;;
esac
if [[ ! -x server/.venv/bin/python ]]; then
  echo '请先按 docs/planner-v1.md 创建 Python 环境并安装依赖。' >&2
  exit 1
fi
if [[ -f server/.env ]]; then
  set -a
  source server/.env
  set +a
fi
if [[ -n "${BUGE_DATA_DIR:-}" && "$BUGE_DATA_DIR" != /* ]]; then
  export BUGE_DATA_DIR="$project_root/$BUGE_DATA_DIR"
fi
backend_pid=''
worker_pid=''
web_pid=''
cleanup() {
  for process_pid in "$backend_pid" "$worker_pid" "$web_pid"; do
    if [[ -n "$process_pid" ]]; then kill "$process_pid" 2>/dev/null || true; fi
  done
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
server/.venv/bin/python -m uvicorn buge.app:create_app --factory --app-dir server --host 127.0.0.1 --port 8000 &
backend_pid=$!
(cd server && exec .venv/bin/python -m buge.reminders) &
worker_pid=$!
"${web_command[@]}" &
web_pid=$!
echo '不鸽工作台 http://127.0.0.1:3000  ·  原校园原型 /legacy'
while kill -0 "$backend_pid" "$worker_pid" "$web_pid" 2>/dev/null; do sleep 1; done
echo '有服务退出，正在停止本次启动的其余服务。' >&2
exit 1
