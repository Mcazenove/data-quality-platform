#!/usr/bin/env python3
"""
数仓血缘追踪与数据质量监控平台 - 命令行入口

用法:
    python main.py lineage parse              # 全量解析SQL血缘
    python main.py lineage impact <db> <table> # 查看表的影响链
    python main.py lineage dag                 # 导出DAG数据
    python main.py quality run [--db <db>]     # 执行质量检查
    python main.py quality report              # 查看质量评分报告
    python main.py scheduler create            # 创建DolphinScheduler工作流
    python main.py scheduler trigger           # 手动触发工作流
    python main.py demo                        # 运行完整演示(本地模式)
"""
import os
import sys
import json
import click
from datetime import date
from tabulate import tabulate

# 确保项目根目录在PATH中
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from src.utils.config_loader import load_config
from src.utils.logger import setup_logger


@click.group()
@click.option('--config', '-c', default=None, help='配置文件路径')
@click.pass_context
def cli(ctx, config):
    """数仓血缘追踪与数据质量监控平台"""
    ctx.ensure_object(dict)
    ctx.obj['config'] = load_config(config)


# ===================== 血缘管理 =====================

@cli.group()
@click.pass_context
def lineage(ctx):
    """SQL血缘解析与管理"""
    pass


@lineage.command('parse')
@click.option('--clear', is_flag=True, help='先清空旧血缘再解析')
@click.pass_context
def lineage_parse(ctx, clear):
    """全量解析SQL脚本血缘关系"""
    config = ctx.obj['config']
    from src.lineage.parser import SQLLineageParser
    from src.metadata.mysql_client import MetaDBClient

    db = MetaDBClient(config)
    parser = SQLLineageParser(config)

    if clear:
        click.echo("🗑  清空旧血缘数据...")
        db.clear_lineage()

    click.echo("🔍 开始扫描并解析SQL脚本...")
    results = parser.parse_all()

    click.echo(f"\n📊 解析结果:")
    click.echo(f"   文件数: {results['files_parsed']} (失败: {results['files_failed']})")
    click.echo(f"   表级血缘: {len(results['table_lineage'])} 条")
    click.echo(f"   字段级血缘: {len(results['column_lineage'])} 条")

    # 写入数据库
    click.echo("\n💾 写入元数据库...")
    db.upsert_table_lineage(results['table_lineage'])
    db.upsert_column_lineage(results['column_lineage'])

    # 展示表级血缘
    if results['table_lineage']:
        click.echo("\n📋 表级血缘关系:")
        table_data = []
        for r in results['table_lineage']:
            table_data.append([
                f"{r['source_db']}.{r['source_table']}",
                "→",
                f"{r['target_db']}.{r['target_table']}",
                os.path.basename(r.get('sql_file', ''))
            ])
        click.echo(tabulate(table_data,
                           headers=["上游表", "", "下游表", "SQL文件"],
                           tablefmt="simple"))

    click.echo("\n✅ 血缘解析完成!")


@lineage.command('impact')
@click.argument('db_name')
@click.argument('table_name')
@click.option('--direction', '-d', type=click.Choice(['down', 'up', 'both']),
              default='both', help='追溯方向')
@click.pass_context
def lineage_impact(ctx, db_name, table_name, direction):
    """查看表的上下游影响链"""
    config = ctx.obj['config']
    from src.lineage.impact_analyzer import ImpactAnalyzer

    analyzer = ImpactAnalyzer(config)
    full_name = f"{db_name}.{table_name}"
    click.echo(f"\n🔗 影响链分析: {full_name}")
    click.echo("=" * 60)

    if direction in ('up', 'both'):
        upstream = analyzer.get_all_upstream(db_name, table_name)
        click.echo(f"\n⬆ 上游依赖 ({len(upstream)} 张表):")
        if upstream:
            for u in upstream:
                indent = "  " * u['depth']
                click.echo(f"   {indent}├── {u['table']} (深度={u['depth']})")
        else:
            click.echo("   (无上游依赖)")

    if direction in ('down', 'both'):
        downstream = analyzer.get_all_downstream(db_name, table_name)
        click.echo(f"\n⬇ 下游影响 ({len(downstream)} 张表):")
        if downstream:
            for d in downstream:
                indent = "  " * d['depth']
                click.echo(f"   {indent}├── {d['table']} (深度={d['depth']})")
                click.echo(f"   {indent}│   路径: {d['path']}")
        else:
            click.echo("   (无下游影响)")


@lineage.command('dag')
@click.option('--output', '-o', default=None, help='输出JSON文件路径')
@click.pass_context
def lineage_dag(ctx, output):
    """导出血缘DAG数据(JSON)"""
    config = ctx.obj['config']
    from src.lineage.impact_analyzer import ImpactAnalyzer

    analyzer = ImpactAnalyzer(config)
    dag_data = analyzer.get_lineage_dag_data()

    if output:
        with open(output, 'w', encoding='utf-8') as f:
            json.dump(dag_data, f, ensure_ascii=False, indent=2)
        click.echo(f"📁 DAG数据已导出: {output}")
    else:
        click.echo(json.dumps(dag_data, ensure_ascii=False, indent=2))

    click.echo(f"\n📊 统计: {dag_data['node_count']} 个节点, {dag_data['edge_count']} 条边")


# ===================== 质量检查 =====================

@cli.group()
@click.pass_context
def quality(ctx):
    """数据质量检查与监控"""
    pass


@quality.command('run')
@click.option('--db', default=None, help='指定检查的数据库(如ods_credit)')
@click.pass_context
def quality_run(ctx, db):
    """执行质量检查"""
    config = ctx.obj['config']
    from src.quality.rule_engine import RuleEngine

    engine = RuleEngine(config)
    click.echo("🔍 开始执行质量检查...")
    summary = engine.run_all_checks(target_db=db)

    click.echo(f"\n📊 检查结果汇总:")
    click.echo(f"   总规则数:  {summary['total_rules']}")
    click.echo(f"   已执行:    {summary['executed']}")
    click.echo(f"   ✓ 通过:   {summary['passed']}")
    click.echo(f"   ✗ 失败:   {summary['failed']}")
    click.echo(f"   通过率:    {summary['pass_rate']}")
    click.echo(f"   检查日期:  {summary['check_date']}")


@quality.command('report')
@click.pass_context
def quality_report(ctx):
    """查看各表质量评分报告"""
    config = ctx.obj['config']
    from src.metadata.mysql_client import MetaDBClient

    db = MetaDBClient(config)
    today = date.today().isoformat()

    with db.get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT layer, db_name, table_name, score, total_rules,
                       passed_rules, failed_rules, score_date
                FROM table_quality_score
                WHERE score_date = %s
                ORDER BY layer, score ASC
            """, (today,))
            scores = cur.fetchall()

    if not scores:
        click.echo("⚠ 今日无质量评分数据, 请先执行 quality run")
        return

    click.echo(f"\n📊 数据质量评分报告 ({today})")
    click.echo("=" * 80)

    table_data = []
    for s in scores:
        score_bar = _score_bar(s['score'])
        table_data.append([
            s['layer'],
            f"{s['db_name']}.{s['table_name']}",
            f"{s['score']:.1f}",
            score_bar,
            s['passed_rules'],
            s['failed_rules'],
            s['total_rules']
        ])

    click.echo(tabulate(table_data,
                        headers=["分层", "表名", "评分", "状态", "通过", "失败", "总计"],
                        tablefmt="simple"))

    # 汇总
    avg_score = sum(s['score'] for s in scores) / len(scores)
    click.echo(f"\n   平均质量评分: {avg_score:.1f}")
    click.echo(f"   监控表数量:   {len(scores)}")


def _score_bar(score: float) -> str:
    """生成评分状态标识"""
    if score >= 90:
        return "🟢 优秀"
    elif score >= 70:
        return "🟡 良好"
    elif score >= 50:
        return "🟠 警告"
    else:
        return "🔴 严重"


# ===================== 调度管理 =====================

@cli.group()
@click.pass_context
def scheduler(ctx):
    """DolphinScheduler 调度管理"""
    pass


@scheduler.command('create')
@click.pass_context
def scheduler_create(ctx):
    """创建质量检查工作流"""
    config = ctx.obj['config']
    from src.scheduler.dolphin_client import DolphinSchedulerClient

    client = DolphinSchedulerClient(config)
    click.echo("📋 创建DolphinScheduler工作流...")

    process_code = client.create_quality_check_workflow()
    if process_code:
        click.echo(f"✅ 工作流创建成功 (code={process_code})")
        click.echo("   设置定时调度(每天06:00)...")
        client.set_cron_schedule(process_code)
    else:
        click.echo("⚠ 工作流创建失败(DolphinScheduler可能未启动)")
        click.echo("   已生成离线DAG配置文件...")
        dag_json = client.generate_dag_config_json()
        output_path = os.path.join("config", "dag_workflow.json")
        with open(output_path, 'w', encoding='utf-8') as f:
            json.dump(dag_json, f, ensure_ascii=False, indent=2)
        click.echo(f"   📁 配置已保存: {output_path}")


@scheduler.command('trigger')
@click.argument('process_code', type=int, required=False)
@click.pass_context
def scheduler_trigger(ctx, process_code):
    """手动触发工作流"""
    config = ctx.obj['config']
    from src.scheduler.dolphin_client import DolphinSchedulerClient

    client = DolphinSchedulerClient(config)
    if process_code:
        success = client.trigger_workflow(process_code)
        if success:
            click.echo("✅ 工作流已触发")
        else:
            click.echo("❌ 触发失败")
    else:
        click.echo("⚠ 请提供工作流code: python main.py scheduler trigger <process_code>")


@scheduler.command('export-dag')
@click.pass_context
def scheduler_export(ctx):
    """导出DAG调度配置JSON"""
    config = ctx.obj['config']
    from src.scheduler.dolphin_client import DolphinSchedulerClient

    client = DolphinSchedulerClient(config)
    dag_json = client.generate_dag_config_json()
    output_path = os.path.join("config", "dag_workflow.json")
    with open(output_path, 'w', encoding='utf-8') as f:
        json.dump(dag_json, f, ensure_ascii=False, indent=2)
    click.echo(f"📁 DAG配置已导出: {output_path}")
    click.echo(json.dumps(dag_json, ensure_ascii=False, indent=2))


# ===================== 演示模式 =====================

@cli.command('demo')
@click.pass_context
def demo(ctx):
    """运行完整演示(本地模式, 不依赖Hive连接)"""
    config = ctx.obj['config']
    from src.lineage.parser import SQLLineageParser
    from src.lineage.impact_analyzer import ImpactAnalyzer
    from src.metadata.mysql_client import MetaDBClient
    from src.scheduler.dolphin_client import DolphinSchedulerClient

    click.echo("=" * 60)
    click.echo("  数仓血缘追踪与数据质量监控平台 - 完整演示")
    click.echo("=" * 60)

    # Step 1: SQL血缘解析
    click.echo("\n" + "─" * 40)
    click.echo("Step 1: SQL血缘解析")
    click.echo("─" * 40)

    parser = SQLLineageParser(config)
    results = parser.parse_all()

    click.echo(f"  解析文件: {results['files_parsed']} 个")
    click.echo(f"  表级血缘: {len(results['table_lineage'])} 条")
    click.echo(f"  字段级血缘: {len(results['column_lineage'])} 条")

    # 写入数据库
    try:
        db = MetaDBClient(config)
        db.clear_lineage()
        db.upsert_table_lineage(results['table_lineage'])
        db.upsert_column_lineage(results['column_lineage'])
        click.echo("  ✅ 血缘数据已写入MySQL")

        # Step 2: 影响链分析
        click.echo("\n" + "─" * 40)
        click.echo("Step 2: 影响链分析 (以ods_user_info为例)")
        click.echo("─" * 40)

        analyzer = ImpactAnalyzer(config)
        downstream = analyzer.get_all_downstream("ods_credit", "ods_user_info")
        click.echo(f"  ods_credit.ods_user_info 下游影响 {len(downstream)} 张表:")
        for d in downstream:
            click.echo(f"    {'  ' * d['depth']}→ {d['table']} (深度={d['depth']})")

        # Step 3: 导出DAG
        click.echo("\n" + "─" * 40)
        click.echo("Step 3: 血缘DAG导出")
        click.echo("─" * 40)

        dag = analyzer.get_lineage_dag_data()
        click.echo(f"  节点数: {dag['node_count']}")
        click.echo(f"  边数:   {dag['edge_count']}")

        dag_path = os.path.join("config", "lineage_dag.json")
        os.makedirs("config", exist_ok=True)
        with open(dag_path, 'w', encoding='utf-8') as f:
            json.dump(dag, f, ensure_ascii=False, indent=2)
        click.echo(f"  📁 DAG已导出: {dag_path}")

        # Step 4: 质量规则展示
        click.echo("\n" + "─" * 40)
        click.echo("Step 4: 质量规则配置")
        click.echo("─" * 40)

        rules = db.get_enabled_rules()
        click.echo(f"  已配置质量规则: {len(rules)} 条")

        rule_stats = {}
        for r in rules:
            t = r['rule_type']
            rule_stats[t] = rule_stats.get(t, 0) + 1
        for rt, cnt in rule_stats.items():
            click.echo(f"    {rt}: {cnt} 条")

        # Step 5: DolphinScheduler DAG配置
        click.echo("\n" + "─" * 40)
        click.echo("Step 5: DolphinScheduler DAG配置")
        click.echo("─" * 40)

        ds_client = DolphinSchedulerClient(config)
        dag_config = ds_client.generate_dag_config_json()
        ds_path = os.path.join("config", "dag_workflow.json")
        with open(ds_path, 'w', encoding='utf-8') as f:
            json.dump(dag_config, f, ensure_ascii=False, indent=2)
        click.echo(f"  📁 调度DAG配置已导出: {ds_path}")
        click.echo(f"  任务数: {len(dag_config['tasks'])}")
        for t in dag_config['tasks']:
            deps = ', '.join(t['dependencies']) if t['dependencies'] else '(无)'
            click.echo(f"    {t['name']} → 依赖: {deps}")

    except Exception as e:
        click.echo(f"\n⚠ 数据库操作失败: {e}")
        click.echo("  提示: 请确保MySQL已启动并执行了 sql/init_metadata.sql")

    click.echo("\n" + "=" * 60)
    click.echo("  演示完成!")
    click.echo("=" * 60)
    click.echo("\n下一步操作:")
    click.echo("  1. 确保MySQL运行并执行: mysql < sql/init_metadata.sql")
    click.echo("  2. 解析血缘: python main.py lineage parse --clear")
    click.echo("  3. 查看影响链: python main.py lineage impact ods_credit ods_user_info")
    click.echo("  4. 执行质量检查: python main.py quality run")
    click.echo("  5. 查看评分报告: python main.py quality report")


if __name__ == '__main__':
    cli()
