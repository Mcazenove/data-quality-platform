"""配置加载工具"""
import os
import yaml


def load_config(config_path: str = None) -> dict:
    """加载YAML配置文件"""
    if config_path is None:
        # 从项目根目录查找
        base_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        config_path = os.path.join(base_dir, "config", "config.yaml")

    if not os.path.exists(config_path):
        raise FileNotFoundError(f"配置文件不存在: {config_path}")

    with open(config_path, 'r', encoding='utf-8') as f:
        config = yaml.safe_load(f)

    return config
