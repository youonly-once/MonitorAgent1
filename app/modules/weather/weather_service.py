"""
天气查询服务模块。

封装对第三方天气接口的调用逻辑，为 MCP/工具层提供统一的数据获取接口。
"""


class WeatherService:
    """
    天气信息服务类。

    目前为简化实现，返回 mock 数据。后续可扩展为真实 HTTP 调用。
    """


    def query(self,city):
        """
        根据城市名称查询天气信息。

        Args:
            city: 目标城市名称，例如 "北京"。

        Returns:
            dict[str, str]: 包含城市和天气状况的字典。
        """

        # 调第三方天气接口

        return {
            "city":city,
            "weather":"晴"
        }