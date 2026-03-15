#!/bin/bash
cd /opt/data-quality-platform
source /etc/profile
python3 main.py quality run >> /opt/data-quality-platform/logs/cron.log 2>&1
echo "--- $(date) 执行完毕 ---" >> /opt/data-quality-platform/logs/cron.log
