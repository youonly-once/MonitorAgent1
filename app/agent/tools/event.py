"""
事件与设备相关工具模块（占位实现）。

提供根据事件 ID、设备 ID 或地理位置查询信息，以及向设备下发命令的工具。
当前均为 mock 实现，后续可接入真实 IoT 平台 API。
"""

from langchain.tools import tool


@tool
def get_event_info(event_id: str) -> dict:
    """
    根据事件 ID 获取事件详细信息。

    Args:
        event_id: 事件唯一标识符。

    Returns:
        dict: 事件信息字典（当前返回空字典）。
    """
    return {}


@tool
def get_device_info_by_id(device_id: str) -> dict:
    """
    根据设备 ID 获取设备详细信息。

    Args:
        device_id: 设备唯一标识符。

    Returns:
        dict: 设备信息字典（当前返回空字典）。
    """
    return {}


@tool
def get_device_info_by_location(longitude: float, latitude: float) -> dict:
    """
    根据经纬度查询该位置的设备信息。

    Args:
        longitude: 经度。
        latitude: 纬度。

    Returns:
        dict: 设备信息字典（当前返回空字典）。
    """
    return {}


@tool
def send_command_to_device(device_id: str, params: dict) -> dict:
    """
    向指定设备下发控制命令。

    Args:
        device_id: 目标设备唯一标识符。
        params: 命令参数字典，内容由具体设备协议决定。

    Returns:
        dict: 命令执行结果（当前返回空字典）。
    """
    return {}
