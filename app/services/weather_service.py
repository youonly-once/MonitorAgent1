class WeatherService:


    def query(self,city):

        # 调第三方天气接口

        return {
            "city":city,
            "weather":"晴"
        }