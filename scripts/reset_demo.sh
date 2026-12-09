#!/usr/bin/env bash
set -euo pipefail

project_root="$(cd "$(dirname "$0")/.." && pwd)"
data_dir="${BUGE_DATA_DIR:-$project_root/server/data}"
if [[ "$data_dir" != /* ]]; then
  data_dir="$project_root/$data_dir"
fi

for port in 3000 8000; do
  if command -v lsof >/dev/null 2>&1 && lsof -nP -iTCP:"$port" -sTCP:LISTEN >/dev/null 2>&1; then
    echo "端口 $port 正在被占用。请先停止工作台（Ctrl+C），再运行本脚本。" >&2
    exit 1
  fi
done

python_bin="$project_root/server/.venv/bin/python"
if [[ ! -x "$python_bin" ]]; then
  echo '未找到 server/.venv。请先按 README 创建 Python 环境并安装依赖。' >&2
  exit 1
fi

force=()
if [[ "${1:-}" == "--force" ]]; then
  force=(--force)
fi

"$python_bin" "$project_root/scripts/seed_demo.py" --data-dir "$data_dir" --backup "${force[@]}"
echo "重置完成。启动：npm run dev:planner"
