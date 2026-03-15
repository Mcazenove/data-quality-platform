"""告警模块 - 规则不通过时触发告警"""
import json
import requests
from datetime import datetime
from typing import Dict
from src.metadata.mysql_client import MetaDBClient
from src.utils.logger import setup_logger


class Alerter:
    """告警发送器

    支持渠道:
    1. log  - 本地日志告警(默认开启)
    2. webhook - HTTP Webhook推送
    3. email - 邮件告警
    """

    def __init__(self, config: dict):
        self.config = config
        self.alert_cfg = config.get("alert", {})
        self.enabled = self.alert_cfg.get("enabled", True)
        self.channels = self.alert_cfg.get("channels", [])
        self.db = MetaDBClient(config)
        self.logger = setup_logger("alerter", config)

    def send_alert(self, rule: dict, check_result: dict):
        """发送告警到所有启用的渠道"""
        if not self.enabled:
            return

        content = self._build_alert_content(rule, check_result)

        for channel in self.channels:
            if not channel.get("enabled", False):
                continue

            ch_type = channel["type"]
            try:
                if ch_type == "log":
                    self._send_log_alert(content, check_result)
                elif ch_type == "webhook":
                    self._send_webhook_alert(content, channel, check_result)
                elif ch_type == "email":
                    self._send_email_alert(content, channel, check_result)
                else:
                    self.logger.warning(f"未知告警渠道: {ch_type}")
                    continue

                # 记录告警日志
                self.db.insert_alert({
                    "rule_id": rule["id"],
                    "rule_name": rule["rule_name"],
                    "target_db": rule["target_db"],
                    "target_table": rule["target_table"],
                    "severity": rule["severity"],
                    "alert_type": ch_type,
                    "alert_content": content
                })

            except Exception as e:
                self.logger.error(f"告警发送失败 [{ch_type}]: {e}")

    def _build_alert_content(self, rule: dict, result: dict) -> str:
        """构建告警内容"""
        severity_emoji = {"CRITICAL": "🔴", "WARNING": "🟡", "INFO": "🔵"}
        emoji = severity_emoji.get(rule["severity"], "⚪")

        content = (
            f"{emoji} 【数据质量告警】\n"
            f"━━━━━━━━━━━━━━━━━━━━━━\n"
            f"告警级别: {rule['severity']}\n"
            f"规则名称: {rule['rule_name']}\n"
            f"规则类型: {rule['rule_type']}\n"
            f"目标表:   {rule['target_db']}.{rule['target_table']}\n"
        )
        if rule.get("target_column"):
            content += f"目标字段: {rule['target_column']}\n"
        content += (
            f"━━━━━━━━━━━━━━━━━━━━━━\n"
            f"检测详情: {result.get('detail_msg', 'N/A')}\n"
            f"检测时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n"
            f"━━━━━━━━━━━━━━━━━━━━━━"
        )
        return content

    def _send_log_alert(self, content: str, result: dict):
        """输出到日志"""
        severity = result.get("severity", "WARNING")
        if severity == "CRITICAL":
            self.logger.critical(f"\n{content}")
        else:
            self.logger.warning(f"\n{content}")

    def _send_webhook_alert(self, content: str, channel: dict, result: dict):
        """发送Webhook(兼容钉钉/飞书/企业微信)"""
        url = channel.get("url")
        if not url:
            return

        payload = {
            "msgtype": "text",
            "text": {"content": content}
        }

        resp = requests.post(url, json=payload, timeout=10)
        if resp.status_code == 200:
            self.logger.info(f"Webhook告警发送成功")
        else:
            self.logger.error(f"Webhook告警失败: HTTP {resp.status_code}")

    def _send_email_alert(self, content: str, channel: dict, result: dict):
        """发送邮件告警"""
        import smtplib
        from email.mime.text import MIMEText

        smtp_host = channel.get("smtp_host")
        smtp_port = channel.get("smtp_port", 465)
        sender = channel.get("sender")
        password = channel.get("password")
        receivers = channel.get("receivers", [])

        if not all([smtp_host, sender, password, receivers]):
            self.logger.warning("邮件配置不完整, 跳过")
            return

        msg = MIMEText(content, 'plain', 'utf-8')
        msg['Subject'] = f"[{result.get('severity', 'WARNING')}] 数据质量告警 - {result.get('rule_name', '')}"
        msg['From'] = sender
        msg['To'] = ','.join(receivers)

        try:
            with smtplib.SMTP_SSL(smtp_host, smtp_port) as server:
                server.login(sender, password)
                server.sendmail(sender, receivers, msg.as_string())
            self.logger.info("邮件告警发送成功")
        except Exception as e:
            self.logger.error(f"邮件发送失败: {e}")
