"""影响链分析模块 - 基于血缘DAG进行上下游追溯"""
from collections import deque
from typing import List, Dict, Set, Tuple
from src.metadata.mysql_client import MetaDBClient
from src.utils.logger import setup_logger


class ImpactAnalyzer:
    """影响链分析器

    功能:
    1. 根据血缘DAG, 追溯任意源表的所有下游受影响表
    2. 反向追溯任意目标表的所有上游依赖表
    3. 输出完整影响链路径
    """

    def __init__(self, config: dict):
        self.config = config
        self.db = MetaDBClient(config)
        self.logger = setup_logger("impact_analyzer", config)
        self._graph = None       # 正向图: source -> [targets]
        self._reverse_graph = None  # 反向图: target -> [sources]

    def _build_graph(self):
        """从数据库加载血缘关系, 构建邻接表"""
        if self._graph is not None:
            return

        lineage = self.db.get_table_lineage_all()
        self._graph = {}
        self._reverse_graph = {}

        for rec in lineage:
            src = f"{rec['source_db']}.{rec['source_table']}"
            tgt = f"{rec['target_db']}.{rec['target_table']}"

            # 正向: src -> tgt
            if src not in self._graph:
                self._graph[src] = []
            self._graph[src].append(tgt)

            # 反向: tgt -> src
            if tgt not in self._reverse_graph:
                self._reverse_graph[tgt] = []
            self._reverse_graph[tgt].append(src)

        self.logger.info(
            f"构建血缘图: {len(self._graph)} 个源节点, "
            f"{len(self._reverse_graph)} 个目标节点"
        )

    def get_all_downstream(self, db_name: str, table_name: str) -> List[Dict]:
        """BFS获取所有下游受影响表(含层级深度)"""
        self._build_graph()
        start = f"{db_name}.{table_name}"
        visited = set()
        result = []
        queue = deque([(start, 0, [start])])

        while queue:
            node, depth, path = queue.popleft()
            if node in visited:
                continue
            visited.add(node)

            if depth > 0:  # 不包含起始节点自身
                result.append({
                    "table": node,
                    "depth": depth,
                    "path": " -> ".join(path)
                })

            for downstream in self._graph.get(node, []):
                if downstream not in visited:
                    queue.append((downstream, depth + 1, path + [downstream]))

        result.sort(key=lambda x: x["depth"])
        self.logger.info(f"[{start}] 下游影响: {len(result)} 张表")
        return result

    def get_all_upstream(self, db_name: str, table_name: str) -> List[Dict]:
        """BFS获取所有上游依赖表(含层级深度)"""
        self._build_graph()
        start = f"{db_name}.{table_name}"
        visited = set()
        result = []
        queue = deque([(start, 0, [start])])

        while queue:
            node, depth, path = queue.popleft()
            if node in visited:
                continue
            visited.add(node)

            if depth > 0:
                result.append({
                    "table": node,
                    "depth": depth,
                    "path": " -> ".join(reversed(path))
                })

            for upstream in self._reverse_graph.get(node, []):
                if upstream not in visited:
                    queue.append((upstream, depth + 1, path + [upstream]))

        result.sort(key=lambda x: x["depth"])
        self.logger.info(f"[{start}] 上游依赖: {len(result)} 张表")
        return result

    def get_full_impact_report(self, db_name: str, table_name: str) -> Dict:
        """生成完整影响链报告"""
        downstream = self.get_all_downstream(db_name, table_name)
        upstream = self.get_all_upstream(db_name, table_name)
        full_name = f"{db_name}.{table_name}"

        return {
            "target_table": full_name,
            "upstream_count": len(upstream),
            "downstream_count": len(downstream),
            "upstream_tables": upstream,
            "downstream_tables": downstream,
            "affected_ads_tables": [
                d for d in downstream if d["table"].startswith("ads_")
            ]
        }

    def get_lineage_dag_data(self) -> Dict:
        """导出完整DAG数据(供前端可视化)"""
        self._build_graph()
        nodes = set()
        edges = []

        lineage = self.db.get_table_lineage_all()
        for rec in lineage:
            src = f"{rec['source_db']}.{rec['source_table']}"
            tgt = f"{rec['target_db']}.{rec['target_table']}"
            nodes.add(src)
            nodes.add(tgt)
            edges.append({"source": src, "target": tgt})

        # 为节点添加层级信息
        node_list = []
        for n in sorted(nodes):
            db_part = n.split('.')[0]
            if 'ods' in db_part:
                layer = 'ODS'
            elif 'dwd' in db_part:
                layer = 'DWD'
            elif 'dws' in db_part:
                layer = 'DWS'
            elif 'ads' in db_part:
                layer = 'ADS'
            else:
                layer = 'OTHER'
            node_list.append({"id": n, "name": n.split('.')[-1], "layer": layer})

        return {
            "nodes": node_list,
            "edges": edges,
            "node_count": len(node_list),
            "edge_count": len(edges)
        }
