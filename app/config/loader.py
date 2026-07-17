"""
配置加载工具模块。

提供 YAML 文件的安全读取能力，供 Settings 初始化时调用。
"""

# config/loader.py

import yaml


def load_yaml(path: str):
    """
    安全加载指定路径的 YAML 文件。

    使用 yaml.safe_load 避免执行任意代码，适用于读取静态配置文件。

    Args:
        path: YAML 文件的相对或绝对路径。

    Returns:
        Any: 解析后的 Python 对象（通常为 dict 或 list）。

    Raises:
        FileNotFoundError: 当指定路径的文件不存在时抛出。
        yaml.YAMLError: 当 YAML 格式非法时抛出。
    """

    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)