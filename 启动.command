#!/bin/bash
# 一键启动抖音运营工作台
cd "$(dirname "$0")" || exit 1

# 从 config.json 读取端口（没配置则用 8848）
PORT=$(python3 -c "import json,sys
try:
    sys.stdout.write(str(json.load(open('config.json')).get('port', 8848)))
except Exception:
    sys.stdout.write('8848')" 2>/dev/null | tr -d '[:space:]')

case "$PORT" in
  ''|*[!0-9]*) PORT=8848 ;;
esac

# 检查是否已在运行
if lsof -ti:$PORT >/dev/null 2>&1; then
  echo "工作台已在运行，直接打开…"
  open_browser "http://127.0.0.1:$PORT"
  exit 0
fi

# 检查 Python
if ! command -v python3 >/dev/null 2>&1; then
  echo "错误：未找到 python3，请先安装 Python 3.8+"
  exit 1
fi

# 跨平台打开浏览器
open_browser() {
  URL="$1"
  if command -v open >/dev/null 2>&1; then
    open "$URL"           # macOS
  elif command -v xdg-open >/dev/null 2>&1; then
    xdg-open "$URL"       # Linux
  else
    echo "请手动打开: $URL"
  fi
}

echo "=========================================="
echo "  抖音运营工作台"
echo "=========================================="
echo ""
mkdir -p data
echo "启动服务，端口: $PORT"
nohup python3 server.py > data/server.log 2>&1 &
sleep 2

if lsof -ti:$PORT >/dev/null 2>&1; then
  echo "已启动: http://127.0.0.1:$PORT"
  open_browser "http://127.0.0.1:$PORT"
else
  echo "启动失败，日志如下："
  tail -20 data/server.log 2>/dev/null
fi
