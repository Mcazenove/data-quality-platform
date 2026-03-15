#!/bin/bash
# ============================================================
# 数仓血缘追踪与数据质量监控平台 - 初始化部署脚本
# 在 Rocky Linux 8 虚拟机上执行
# ============================================================
set -e

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT_DIR="$(dirname "$SCRIPT_DIR")"
cd "$PROJECT_DIR"

echo "============================================="
echo " 数仓血缘追踪与数据质量监控平台 - 初始化"
echo "============================================="

# 颜色定义
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m'

info()  { echo -e "${GREEN}[INFO]${NC} $1"; }
warn()  { echo -e "${YELLOW}[WARN]${NC} $1"; }
error() { echo -e "${RED}[ERROR]${NC} $1"; }

# -----------------------------------------------------------
# Step 1: 检查Python环境
# -----------------------------------------------------------
info "Step 1: 检查Python环境..."

if command -v python3 &> /dev/null; then
    PY_VER=$(python3 --version 2>&1)
    info "Python版本: $PY_VER"
else
    error "Python3未安装, 请先安装: sudo yum install python3 python3-pip"
    exit 1
fi

# -----------------------------------------------------------
# Step 2: 安装Python依赖
# -----------------------------------------------------------
info "Step 2: 安装Python依赖..."
pip3 install -r requirements.txt --quiet 2>/dev/null || {
    warn "pip install遇到问题, 尝试 --user 模式..."
    pip3 install -r requirements.txt --user --quiet
}
info "Python依赖安装完成"

# -----------------------------------------------------------
# Step 3: 初始化MySQL元数据库
# -----------------------------------------------------------
info "Step 3: 初始化MySQL元数据库..."

# 从配置读取MySQL连接信息(简化为默认值)
MYSQL_HOST=${MYSQL_HOST:-localhost}
MYSQL_PORT=${MYSQL_PORT:-3306}
MYSQL_USER=${MYSQL_USER:-root}
MYSQL_PASS=${MYSQL_PASS:-root123}

# 检测MySQL容器
if docker ps --format '{{.Names}}' | grep -q mysql; then
    info "检测到MySQL Docker容器运行中"
    # 通过Docker执行SQL
    MYSQL_CONTAINER=$(docker ps --format '{{.Names}}' | grep mysql | head -1)
    docker exec -i "$MYSQL_CONTAINER" mysql -u"$MYSQL_USER" -p"$MYSQL_PASS" < sql/init_metadata.sql && {
        info "元数据库初始化成功 (via Docker)"
    } || {
        warn "Docker MySQL执行失败, 尝试本地连接..."
        mysql -h"$MYSQL_HOST" -P"$MYSQL_PORT" -u"$MYSQL_USER" -p"$MYSQL_PASS" < sql/init_metadata.sql
    }
elif command -v mysql &> /dev/null; then
    info "使用本地MySQL客户端..."
    mysql -h"$MYSQL_HOST" -P"$MYSQL_PORT" -u"$MYSQL_USER" -p"$MYSQL_PASS" < sql/init_metadata.sql
    info "元数据库初始化成功"
else
    warn "MySQL客户端未找到, 请手动执行: mysql < sql/init_metadata.sql"
fi

# 创建DataGear视图
info "创建DataGear监控视图..."
if docker ps --format '{{.Names}}' | grep -q mysql; then
    docker exec -i "$MYSQL_CONTAINER" mysql -u"$MYSQL_USER" -p"$MYSQL_PASS" < sql/datagear_views.sql 2>/dev/null || {
        warn "DataGear视图创建失败(非致命), 可稍后手动执行"
    }
fi

# -----------------------------------------------------------
# Step 4: 运行血缘解析
# -----------------------------------------------------------
info "Step 4: 运行SQL血缘解析..."
python3 main.py lineage parse --clear

# -----------------------------------------------------------
# Step 5: 导出配置
# -----------------------------------------------------------
info "Step 5: 导出DAG调度配置..."
python3 main.py scheduler export-dag

# -----------------------------------------------------------
# Step 6: 运行单元测试
# -----------------------------------------------------------
info "Step 6: 运行单元测试..."
python3 -m pytest tests/ -v --tb=short 2>/dev/null || {
    python3 -m unittest discover -s tests -v 2>&1 | tail -20
}

# -----------------------------------------------------------
# 完成
# -----------------------------------------------------------
echo ""
echo "============================================="
info "初始化完成!"
echo "============================================="
echo ""
echo "后续步骤:"
echo "  1. 解析血缘:     python3 main.py lineage parse --clear"
echo "  2. 查看影响链:   python3 main.py lineage impact ods_credit ods_user_info"
echo "  3. 执行质量检查: python3 main.py quality run"
echo "  4. 查看评分:     python3 main.py quality report"
echo "  5. 完整演示:     python3 main.py demo"
echo ""
echo "DataGear可视化:"
echo "  1. 访问 http://localhost:50401"
echo "  2. 添加MySQL数据源: lineage_meta"
echo "  3. 基于 v_* 视图创建图表看板"
echo ""
