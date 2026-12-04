#!/bin/bash
# 一键启动抖音工作台
cd "$(dirname "$0")" || exit 1

# 检查是否已在运行
if lsof -ti:8848 >/dev/null 2>&1; then
  echo "工作台已在运行，直接打开…"
  open "http://127.0.0.1:8848"
  exit 0
fi

echo "=========================================="
echo "  抖音运营工作台"
echo "=========================================="
echo ""
echo "启动服务…"
nohup python3 server.py > data/server.log 2>&1 &
sleep 2

if lsof -ti:8848 >/dev/null 2>&1; then
  echo "已启动: http://127.0.0.1:8848"
  open "http://127.0.0.1:8848"
else
  echo "启动失败，查看日志: data/server.log"
  tail -20 data/server.log
fi
