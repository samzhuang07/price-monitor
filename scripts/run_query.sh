#!/bin/bash
# 价格查询系统启动脚本
# 使用方法: ./scripts/run_query.sh

set -e

PROJECT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
cd "$PROJECT_DIR"

# 确保项目在 Python 路径中
export PYTHONPATH="$PROJECT_DIR/src:$PYTHONPATH"

# 检查 Python 版本
PYTHON_VERSION=$(python3 -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')")
echo "Python 版本: $PYTHON_VERSION"

# 检查必要的依赖
echo "检查依赖..."
python3 -c "import requests, bs4, matplotlib, yaml" 2>/dev/null || {
    echo "❌ 缺少必要依赖，正在安装..."
    python3 -m pip install -r requirements.txt
}

# 创建必要的目录
mkdir -p data logs reports reports/charts

# 启动交互式查询系统
echo ""
python3 -m price_monitor.query_cli "$@"
