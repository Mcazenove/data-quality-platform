"""DolphinScheduler API 集成模块 - 调度任务管理"""
import json
import requests
from typing import Dict, List, Optional
from src.utils.logger import setup_logger


class DolphinSchedulerClient:
    """DolphinScheduler REST API 客户端

    功能:
    1. 创建/管理项目
    2. 创建工作流(质量检查DAG)
    3. 定时调度管理
    4. 查询任务执行状态
    """

    def __init__(self, config: dict):
        self.config = config
        ds_cfg = config.get("dolphinscheduler", {})
        self.base_url = ds_cfg.get("base_url", "http://localhost:12345/dolphinscheduler")
        self.token = ds_cfg.get("token", "")
        self.project_name = ds_cfg.get("project_name", "credit-quality-monitor")
        self.logger = setup_logger("dolphin_scheduler", config)
        self._project_code = None

    @property
    def headers(self) -> dict:
        return {
            "token": self.token,
            "Content-Type": "application/json"
        }

    def _request(self, method: str, path: str, **kwargs) -> Optional[Dict]:
        """通用请求封装"""
        url = f"{self.base_url}{path}"
        try:
            resp = requests.request(method, url, headers=self.headers, timeout=30, **kwargs)
            data = resp.json()
            if data.get("code") == 0:
                return data.get("data")
            else:
                self.logger.error(f"API错误: {data.get('msg', 'unknown')} (path={path})")
                return None
        except requests.exceptions.ConnectionError:
            self.logger.warning(f"DolphinScheduler连接失败: {url} (服务可能未启动)")
            return None
        except Exception as e:
            self.logger.error(f"请求异常: {e}")
            return None

    # ============== 项目管理 ==============

    def get_or_create_project(self) -> Optional[int]:
        """获取或创建项目, 返回projectCode"""
        if self._project_code:
            return self._project_code

        # 查询已有项目
        data = self._request("GET", "/projects", params={
            "pageSize": 100, "pageNo": 1, "searchVal": self.project_name
        })
        if data and data.get("totalList"):
            for proj in data["totalList"]:
                if proj["name"] == self.project_name:
                    self._project_code = proj["code"]
                    self.logger.info(f"找到已有项目: {self.project_name} (code={self._project_code})")
                    return self._project_code

        # 创建新项目
        data = self._request("POST", "/projects", json={
            "projectName": self.project_name,
            "description": "数仓血缘追踪与数据质量监控平台 - 自动调度"
        })
        if data:
            self._project_code = data.get("code")
            self.logger.info(f"创建项目成功: {self.project_name} (code={self._project_code})")
            return self._project_code

        return None

    # ============== 工作流管理 ==============

    def create_quality_check_workflow(self) -> Optional[int]:
        """创建质量检查DAG工作流"""
        project_code = self.get_or_create_project()
        if not project_code:
            self.logger.error("无法获取项目, 跳过工作流创建")
            return None

        # 定义任务节点
        task_definitions = [
            {
                "name": "lineage_parse",
                "description": "SQL血缘解析",
                "taskType": "SHELL",
                "taskParams": {
                    "rawScript": "cd /opt/data-quality-platform && python main.py lineage parse",
                    "localParams": [],
                    "resourceList": []
                },
                "flag": "YES",
                "taskPriority": "MEDIUM",
                "workerGroup": "default",
                "failRetryTimes": 1,
                "failRetryInterval": 1,
                "timeoutFlag": "OPEN",
                "timeout": 30
            },
            {
                "name": "quality_check_ods",
                "description": "ODS层质量检查",
                "taskType": "SHELL",
                "taskParams": {
                    "rawScript": "cd /opt/data-quality-platform && python main.py quality run --db ods_credit",
                    "localParams": [],
                    "resourceList": []
                },
                "flag": "YES",
                "taskPriority": "HIGH",
                "workerGroup": "default",
                "failRetryTimes": 2,
                "failRetryInterval": 1,
                "timeoutFlag": "OPEN",
                "timeout": 60
            },
            {
                "name": "quality_check_dwd",
                "description": "DWD层质量检查",
                "taskType": "SHELL",
                "taskParams": {
                    "rawScript": "cd /opt/data-quality-platform && python main.py quality run --db dwd_credit",
                    "localParams": [],
                    "resourceList": []
                },
                "flag": "YES",
                "taskPriority": "HIGH",
                "workerGroup": "default",
                "failRetryTimes": 2,
                "failRetryInterval": 1,
                "timeoutFlag": "OPEN",
                "timeout": 60
            },
            {
                "name": "quality_check_dws",
                "description": "DWS层质量检查",
                "taskType": "SHELL",
                "taskParams": {
                    "rawScript": "cd /opt/data-quality-platform && python main.py quality run --db dws_credit",
                    "localParams": [],
                    "resourceList": []
                },
                "flag": "YES",
                "taskPriority": "HIGH",
                "workerGroup": "default",
                "failRetryTimes": 2,
                "failRetryInterval": 1,
                "timeoutFlag": "OPEN",
                "timeout": 60
            },
            {
                "name": "quality_check_ads",
                "description": "ADS层质量检查",
                "taskType": "SHELL",
                "taskParams": {
                    "rawScript": "cd /opt/data-quality-platform && python main.py quality run --db ads_credit",
                    "localParams": [],
                    "resourceList": []
                },
                "flag": "YES",
                "taskPriority": "HIGH",
                "workerGroup": "default",
                "failRetryTimes": 2,
                "failRetryInterval": 1,
                "timeoutFlag": "OPEN",
                "timeout": 60
            },
            {
                "name": "quality_score_report",
                "description": "质量评分汇总",
                "taskType": "SHELL",
                "taskParams": {
                    "rawScript": "cd /opt/data-quality-platform && python main.py quality report",
                    "localParams": [],
                    "resourceList": []
                },
                "flag": "YES",
                "taskPriority": "MEDIUM",
                "workerGroup": "default",
                "failRetryTimes": 1,
                "failRetryInterval": 1,
                "timeoutFlag": "OPEN",
                "timeout": 15
            }
        ]

        # DAG依赖关系:
        # lineage_parse -> quality_check_ods -> quality_check_dwd -> quality_check_dws
        #                                                                  -> quality_check_ads -> quality_score_report
        relations = [
            {"name": "lineage_parse", "preTaskList": []},
            {"name": "quality_check_ods", "preTaskList": ["lineage_parse"]},
            {"name": "quality_check_dwd", "preTaskList": ["quality_check_ods"]},
            {"name": "quality_check_dws", "preTaskList": ["quality_check_dwd"]},
            {"name": "quality_check_ads", "preTaskList": ["quality_check_dws"]},
            {"name": "quality_score_report", "preTaskList": ["quality_check_ads"]}
        ]

        payload = {
            "name": "credit_dw_quality_daily",
            "description": "信贷数仓每日质量检查DAG",
            "taskDefinitionJson": json.dumps(task_definitions),
            "taskRelationJson": json.dumps(relations),
            "tenantCode": "default",
            "executionType": "PARALLEL",
            "timeout": 120,
            "globalParams": "[]",
            "scheduleJson": ""
        }

        data = self._request(
            "POST",
            f"/projects/{project_code}/process-definition",
            json=payload
        )

        if data:
            process_code = data.get("code")
            self.logger.info(f"创建工作流成功: credit_dw_quality_daily (code={process_code})")
            return process_code
        return None

    def set_cron_schedule(self, process_code: int, cron: str = "0 0 6 * * ? *") -> bool:
        """设置定时调度 (默认每天6:00)"""
        project_code = self.get_or_create_project()
        if not project_code:
            return False

        payload = {
            "processDefinitionCode": process_code,
            "schedule": json.dumps({
                "startTime": "2025-01-01 00:00:00",
                "endTime": "2099-12-31 00:00:00",
                "crontab": cron,
                "timezoneId": "Asia/Shanghai"
            }),
            "failureStrategy": "CONTINUE",
            "warningType": "FAILURE",
            "processInstancePriority": "MEDIUM",
            "workerGroup": "default"
        }

        data = self._request(
            "POST",
            f"/projects/{project_code}/schedules",
            json=payload
        )

        if data:
            self.logger.info(f"定时调度设置成功: cron={cron}")
            return True
        return False

    def trigger_workflow(self, process_code: int) -> bool:
        """手动触发工作流执行"""
        project_code = self.get_or_create_project()
        if not project_code:
            return False

        payload = {
            "processDefinitionCode": process_code,
            "failureStrategy": "CONTINUE",
            "warningType": "NONE",
            "scheduleTime": "",
            "startNodeList": "",
            "taskDependType": "TASK_POST",
            "execType": "START_PROCESS",
            "runMode": "RUN_MODE_SERIAL",
            "processInstancePriority": "MEDIUM",
            "workerGroup": "default"
        }

        data = self._request(
            "POST",
            f"/projects/{project_code}/executors/start-process-instance",
            json=payload
        )

        if data:
            self.logger.info(f"工作流触发成功")
            return True
        return False

    def get_workflow_status(self, process_code: int) -> Optional[Dict]:
        """查询工作流最新执行状态"""
        project_code = self.get_or_create_project()
        if not project_code:
            return None

        data = self._request(
            "GET",
            f"/projects/{project_code}/process-instances",
            params={
                "processDefinitionCode": process_code,
                "pageNo": 1,
                "pageSize": 1
            }
        )

        if data and data.get("totalList"):
            instance = data["totalList"][0]
            return {
                "id": instance.get("id"),
                "name": instance.get("name"),
                "state": instance.get("state"),
                "startTime": instance.get("startTime"),
                "endTime": instance.get("endTime"),
                "runTimes": instance.get("runTimes"),
                "duration": instance.get("duration")
            }
        return None

    def generate_dag_config_json(self) -> Dict:
        """生成DAG配置JSON(供离线部署或手动导入)"""
        dag_config = {
            "projectName": self.project_name,
            "processName": "credit_dw_quality_daily",
            "description": "信贷数仓每日质量检查DAG",
            "schedule": {
                "cron": "0 0 6 * * ? *",
                "timezone": "Asia/Shanghai",
                "startTime": "2025-01-01 00:00:00",
                "endTime": "2099-12-31 00:00:00"
            },
            "tasks": [
                {
                    "name": "lineage_parse",
                    "type": "SHELL",
                    "command": "cd /opt/data-quality-platform && python main.py lineage parse",
                    "dependencies": [],
                    "retry": 1,
                    "timeout_min": 30
                },
                {
                    "name": "quality_check_ods",
                    "type": "SHELL",
                    "command": "cd /opt/data-quality-platform && python main.py quality run --db ods_credit",
                    "dependencies": ["lineage_parse"],
                    "retry": 2,
                    "timeout_min": 60
                },
                {
                    "name": "quality_check_dwd",
                    "type": "SHELL",
                    "command": "cd /opt/data-quality-platform && python main.py quality run --db dwd_credit",
                    "dependencies": ["quality_check_ods"],
                    "retry": 2,
                    "timeout_min": 60
                },
                {
                    "name": "quality_check_dws",
                    "type": "SHELL",
                    "command": "cd /opt/data-quality-platform && python main.py quality run --db dws_credit",
                    "dependencies": ["quality_check_dwd"],
                    "retry": 2,
                    "timeout_min": 60
                },
                {
                    "name": "quality_check_ads",
                    "type": "SHELL",
                    "command": "cd /opt/data-quality-platform && python main.py quality run --db ads_credit",
                    "dependencies": ["quality_check_dws"],
                    "retry": 2,
                    "timeout_min": 60
                },
                {
                    "name": "quality_score_report",
                    "type": "SHELL",
                    "command": "cd /opt/data-quality-platform && python main.py quality report",
                    "dependencies": ["quality_check_ads"],
                    "retry": 1,
                    "timeout_min": 15
                }
            ],
            "globalParams": {},
            "failureStrategy": "CONTINUE",
            "alertOnFailure": True
        }
        return dag_config
