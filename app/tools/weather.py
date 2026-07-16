from langchain.tools import tool
from app.services.weather_service import WeatherService


weather_service = WeatherService()


@tool
def get_temperature(city:str):
    """
    查询城市温度
    """
    return weather_service.query(city)

@tool
def get_humidity(city:str):
    """
    查询城市湿度
    """
    return "湿度20"