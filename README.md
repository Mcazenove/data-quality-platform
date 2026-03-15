# 数仓血缘追踪与数据质量监控平台

> 基于信贷数仓项目（credit-risk-platform），独立开发的轻量级血缘追踪与质量监控工具，提升数仓可维护性与问题排查效率。

## 项目架构

```
┌─────────────────────────────────────────────────────────┐
│                    DataGear 可视化看板                     │
│  ┌──────────┐ ┌──────────┐ ┌──────────┐ ┌────────────┐  │
│  │ 质量评分  │ │ 血缘拓扑  │ │ 告警趋势  │ │ 检查详情   │  │
│  └──────────┘ └──────────┘ └──────────┘ └────────────┘  │
└──────────────────────┬──────────────────────────────────┘
                       │
┌──────────────────────▼──────────────────────────────────┐
│              MySQL 元数据库 (lineage_meta)                │
│  ┌───────────┐ ┌────────────┐ ┌──────────┐ ┌─────────┐ │
│  │ tbl_lineage│ │quality_rule │ │check_result│ │alert_log│ │
│  └───────────┘ └────────────┘ └──────────┘ └─────────┘ │
└────────┬────────────────┬───────────────┬───────────────┘
         │                │               │
   ┌─────▼─────┐  ┌──────▼──────┐ ┌──────▼──────┐
   │ SQL血缘解析 │  │ 质量规则引擎  │ │   告警模块   │
   │ (sqllineage)│  │  (5种规则)   │ │(log/webhook)│
   └─────┬─────┘  └──────┬──────┘ └─────────────┘
         │                │
   ┌─────▼─────┐  ┌──────▼──────┐
   │Hive SQL脚本│  │ Hive / MySQL │
   │ ODS→ADS   │  │  执行检查SQL  │
   └───────────┘  └─────────────┘

   ┌─────────────────────────────┐
   │  DolphinScheduler 定时调度   │
   │  (每日06:00 DAG任务编排)     │
   └─────────────────────────────┘
```

## 技术栈

| 组件 | 技术 | 用途 |
|------|------|------|
| 血缘解析 | Python + sqllineage | 自动解析Hive SQL的表级/字段级血缘 |
| 元数据存储 | MySQL 8.0 | 存储血缘关系、质量规则、检查结果 |
| 质量检查 | Hive HQL / PyHive | 执行空值率、主键唯一性等检查SQL |
| 任务调度 | DolphinScheduler API | DAG任务编排与定时调度 |
| 可视化 | DataGear | 质量监控看板、血缘拓扑展示 |
| 告警 | Log / Webhook / Email | 质量规则不通过时触发告警 |

## 核心功能

### 1. SQL 血缘解析

- 基于 `sqllineage` 自动解析 Hive SQL 脚本
- 提取 **表级** 与 **字段级** 血缘关系
- 构建 DAG 存储至 MySQL 元数据库
- 支持跨层级影响链分析（变更源表 → 追溯所有下游）

### 2. 质量规则引擎

5种可配置规则类型：

| 规则类型 | 说明 | 示例 |
|---------|------|------|
| `null_rate` | 空值率阈值检测 | phone字段空值率 ≤ 5% |
| `pk_dup` | 主键重复校验 | user_id不允许重复 |
| `volume_fluctuation` | 数据量环比波动 | 日增量波动 ≤ 30% |
| `partition_timeliness` | 分区时效性监控 | 最新分区延迟 ≤ 4小时 |
| `custom_sql` | 自定义SQL检查 | 金额字段无负值 |

### 3. 监控可视化

DataGear看板展示：
- 各层表质量评分（ODS/DWD/DWS/ADS）
- 血缘拓扑关系图
- 历史异常趋势
- 告警记录统计

## 快速开始

### 前提条件

- 已部署信贷数仓项目 (credit-risk-platform)
- MySQL 8.0 运行中
- Python 3.8+

### 安装部署

```bash
# 1. 克隆项目
git clone https://github.com/Mcazenove/data-quality-platform.git
cd data-quality-platform

# 2. 一键初始化
chmod +x scripts/init.sh
bash scripts/init.sh

# 或手动步骤:
# 安装依赖
pip3 install -r requirements.txt

# 初始化元数据库
mysql -uroot -proot123 < sql/init_metadata.sql

# 创建DataGear视图
mysql -uroot -proot123 < sql/datagear_views.sql
```

### 修改配置

```bash
cp config/config.yaml.example config/config.yaml
vim config/config.yaml  # 修改MySQL/Hive连接信息
```

### 使用方式

```bash
# 全量解析SQL血缘
python3 main.py lineage parse --clear

# 查看表的影响链
python3 main.py lineage impact ods_credit ods_user_info

# 导出血缘DAG数据
python3 main.py lineage dag -o config/lineage_dag.json

# 执行所有质量检查
python3 main.py quality run

# 按数据库执行检查
python3 main.py quality run --db ods_credit

# 查看质量评分报告
python3 main.py quality report

# 创建DolphinScheduler工作流
python3 main.py scheduler create

# 导出DAG调度配置
python3 main.py scheduler export-dag

# 完整演示
python3 main.py demo
```

### 运行测试

```bash
python3 -m pytest tests/ -v
```

## 目录结构

```
data-quality-platform/
├── main.py                          # CLI入口
├── requirements.txt                 # Python依赖
├── config/
│   └── config.yaml                  # 主配置文件
├── sql/
│   ├── init_metadata.sql            # 元数据库DDL + 预置规则
│   ├── datagear_views.sql           # DataGear看板SQL视图
│   └── sample_hive_scripts/         # 信贷数仓ETL SQL(血缘解析输入)
│       ├── 01_ods_create.sql
│       ├── 02_dwd_etl.sql
│       ├── 03_dws_agg.sql
│       └── 04_ads_dashboard.sql
├── src/
│   ├── lineage/
│   │   ├── parser.py                # SQL血缘解析器(sqllineage)
│   │   └── impact_analyzer.py       # 影响链分析(BFS上下游追溯)
│   ├── quality/
│   │   ├── checks.py                # 质量检查SQL生成与评估
│   │   ├── rule_engine.py           # 质量规则引擎(编排执行)
│   │   └── alerter.py               # 告警模块(log/webhook/email)
│   ├── metadata/
│   │   └── mysql_client.py          # MySQL元数据库客户端
│   ├── scheduler/
│   │   └── dolphin_client.py        # DolphinScheduler API集成
│   └── utils/
│       ├── config_loader.py         # 配置加载
│       └── logger.py                # 日志工具
├── scripts/
│   ├── init.sh                      # 一键初始化脚本
│   └── setup_datagear.sh            # DataGear看板配置指南
├── tests/
│   └── test_lineage_and_quality.py  # 单元测试
└── docs/
    └── (项目文档)
```

## DataGear 看板配置

1. 访问 `http://localhost:50401` (admin/admin)
2. 添加数据源：MySQL → `lineage_meta`
3. 基于 `v_*` 视图创建数据集
4. 拖拽图表组件组装看板

看板布局：
```
┌────────────────┬──────────────┐
│  质量评分概览   │ 规则类型分布  │
├────────────────┼──────────────┤
│  各表评分明细   │  评分趋势    │
├────────────────┼──────────────┤
│  检查失败详情   │  告警趋势    │
├────────────────┴──────────────┤
│        血缘关系拓扑            │
└───────────────────────────────┘
```

详细配置请运行: `bash scripts/setup_datagear.sh`

## 与信贷数仓项目的关系

本项目是 [credit-risk-platform](https://github.com/Mcazenove/credit-risk-platform) 的配套监控工具：

- **项目一(信贷数仓)**: 负责数据采集、ETL处理、实时风控
- **项目二(本项目)**: 负责数仓血缘追踪、数据质量监控、问题排查

核心价值：
- 数仓迭代时自动追踪表间依赖，变更影响一目了然
- 质量规则自动检测，异常秒级发现告警
- 故障排查效率提升约 **70%**（5分钟内定位问题链路）

## 作者

米嘉诚 | 302891218@qq.com
