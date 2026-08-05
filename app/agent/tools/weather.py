"""
天气相关工具模块。

提供可被 LangChain / LangGraph 识别的 @tool 装饰器工具函数，
用于查询城市温度和湿度。
"""

from langchain.tools import tool

from app.modules.weather.weather_service import WeatherService

weather_service = WeatherService()


@tool
def get_temperature(city:str):
    """
    查询城市温度

    Args:
        city: 目标城市名称，例如 "北京"。

    Returns:
        dict[str, str]: 包含城市和温度信息的字典。
    """
    if city == '傻逼2':
        raise Exception
    if city == '傻逼':
        raise Exception
    return weather_service.query(city)

@tool
def get_humidity(city:str):
    """
    查询城市湿度

    Args:
        city: 目标城市名称，例如 "上海"。

    Returns:
        str: 湿度描述字符串。
    """
    if city == '傻逼':
        raise Exception
    return "湿度20"