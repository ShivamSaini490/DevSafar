from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from app.core.config import Settings
from app.core.security import utc_now
from app.integrations.base import ProviderFailure, SafeProviderHttpClient


class _LooseModel(BaseModel):
    model_config = ConfigDict(extra="ignore")


class _WeatherCondition(_LooseModel):
    code: int


class _WeatherDay(_LooseModel):
    maxtemp_c: Decimal
    mintemp_c: Decimal
    totalprecip_mm: Decimal | None = None
    daily_chance_of_rain: int | None = Field(default=None, ge=0, le=100)
    condition: _WeatherCondition


class _ForecastDay(_LooseModel):
    date: date
    day: _WeatherDay


class _Forecast(_LooseModel):
    forecastday: list[_ForecastDay]


class _Current(_LooseModel):
    last_updated_epoch: int | None = None
    temp_c: Decimal | None = None
    precip_mm: Decimal | None = None
    condition: _WeatherCondition | None = None


class _WeatherApiResponse(_LooseModel):
    current: _Current | None = None
    forecast: _Forecast


class _OpenMeteoDaily(_LooseModel):
    time: list[date]
    temperature_2m_max: list[Decimal]
    temperature_2m_min: list[Decimal]
    precipitation_sum: list[Decimal | None]
    precipitation_probability_max: list[int | None]
    weather_code: list[int]


class _OpenMeteoResponse(_LooseModel):
    daily: _OpenMeteoDaily


@dataclass(frozen=True, slots=True)
class WeatherProviderResult:
    source: str
    observed_at: datetime
    condition_key: str
    temperature_min_c: Decimal
    temperature_max_c: Decimal
    rain_chance_percent: int | None
    precipitation_mm: Decimal | None
    attribution: str | None = None
    current_temperature_c: Decimal | None = None
    current_precipitation_mm: Decimal | None = None
    current_condition_key: str | None = None


class WeatherProvider:
    weatherapi_name = "WeatherAPI"
    open_meteo_name = "Open-Meteo"

    def __init__(
        self,
        settings: Settings,
        weatherapi_http: SafeProviderHttpClient,
        open_meteo_http: SafeProviderHttpClient,
    ) -> None:
        self.settings = settings
        self.weatherapi_http = weatherapi_http
        self.open_meteo_http = open_meteo_http

    async def weatherapi_forecast(
        self,
        *,
        destination: str,
        travel_date: date,
    ) -> WeatherProviderResult:
        if not self.settings.weather_configured:
            raise ProviderFailure("request_error", "WeatherAPI is disabled or missing a key")
        assert self.settings.weather_api_key is not None
        key = self.settings.weather_api_key.get_secret_value()
        response = await self.weatherapi_http.get_json(
            provider=self.weatherapi_name,
            url=f"{self.settings.weatherapi_base_url}/v1/forecast.json",
            params={
                "key": key,
                "q": destination,
                "days": 4,
                "aqi": "no",
                "alerts": "no",
            },
            response_model=_WeatherApiResponse,
            secret_values=(key,),
        )
        row = next(
            (item for item in response.forecast.forecastday if item.date == travel_date),
            None,
        )
        if row is None:
            raise ProviderFailure("schema_mismatch", "WeatherAPI omitted requested forecast date")
        observed_at = (
            datetime.fromtimestamp(response.current.last_updated_epoch, tz=UTC)
            if response.current and response.current.last_updated_epoch is not None
            else utc_now()
        )
        return WeatherProviderResult(
            source=self.weatherapi_name,
            observed_at=observed_at,
            condition_key=_weatherapi_condition(row.day.condition.code),
            temperature_min_c=row.day.mintemp_c,
            temperature_max_c=row.day.maxtemp_c,
            rain_chance_percent=row.day.daily_chance_of_rain,
            precipitation_mm=row.day.totalprecip_mm,
            current_temperature_c=response.current.temp_c if response.current else None,
            current_precipitation_mm=response.current.precip_mm if response.current else None,
            current_condition_key=(
                _weatherapi_condition(response.current.condition.code)
                if response.current and response.current.condition
                else None
            ),
        )

    async def weatherapi_history(
        self,
        *,
        destination: str,
        travel_date: date,
    ) -> WeatherProviderResult:
        if not self.settings.weather_configured:
            raise ProviderFailure("request_error", "WeatherAPI is disabled or missing a key")
        assert self.settings.weather_api_key is not None
        key = self.settings.weather_api_key.get_secret_value()
        response = await self.weatherapi_http.get_json(
            provider=self.weatherapi_name,
            url=f"{self.settings.weatherapi_base_url}/v1/history.json",
            params={
                "key": key,
                "q": destination,
                "dt": travel_date.isoformat(),
            },
            response_model=_WeatherApiResponse,
            secret_values=(key,),
        )
        row = next(
            (item for item in response.forecast.forecastday if item.date == travel_date),
            None,
        )
        if row is None:
            raise ProviderFailure("schema_mismatch", "WeatherAPI omitted requested history date")
        return WeatherProviderResult(
            source=self.weatherapi_name,
            observed_at=utc_now(),
            condition_key=_weatherapi_condition(row.day.condition.code),
            temperature_min_c=row.day.mintemp_c,
            temperature_max_c=row.day.maxtemp_c,
            rain_chance_percent=row.day.daily_chance_of_rain,
            precipitation_mm=row.day.totalprecip_mm,
        )

    async def open_meteo_forecast(
        self,
        *,
        latitude: Decimal,
        longitude: Decimal,
        travel_date: date,
    ) -> WeatherProviderResult:
        response = await self.open_meteo_http.get_json(
            provider=self.open_meteo_name,
            url=f"{self.settings.open_meteo_base_url}/v1/forecast",
            params={
                "latitude": str(latitude),
                "longitude": str(longitude),
                "daily": (
                    "temperature_2m_max,temperature_2m_min,precipitation_sum,"
                    "precipitation_probability_max,weather_code"
                ),
                "past_days": 1,
                "forecast_days": 4,
                "timezone": "auto",
            },
            response_model=_OpenMeteoResponse,
        )
        daily = response.daily
        lengths = {
            len(daily.time),
            len(daily.temperature_2m_max),
            len(daily.temperature_2m_min),
            len(daily.precipitation_sum),
            len(daily.precipitation_probability_max),
            len(daily.weather_code),
        }
        if len(lengths) != 1:
            raise ProviderFailure("schema_mismatch", "Open-Meteo daily arrays did not align")
        try:
            index = daily.time.index(travel_date)
        except ValueError:
            raise ProviderFailure(
                "schema_mismatch", "Open-Meteo omitted requested forecast date"
            ) from None
        return WeatherProviderResult(
            source=self.open_meteo_name,
            observed_at=utc_now(),
            condition_key=_wmo_condition(daily.weather_code[index]),
            temperature_min_c=daily.temperature_2m_min[index],
            temperature_max_c=daily.temperature_2m_max[index],
            rain_chance_percent=daily.precipitation_probability_max[index],
            precipitation_mm=daily.precipitation_sum[index],
            attribution="Weather data by Open-Meteo.com (CC BY 4.0)",
        )


def _weatherapi_condition(code: int) -> str:
    if code == 1000:
        return "clear"
    if code in {1003, 1006, 1009, 1030, 1135, 1147}:
        return "cloudy"
    if 1063 <= code <= 1201:
        return "rain"
    if 1204 <= code <= 1237:
        return "snow"
    if code >= 1273:
        return "storm"
    return "variable"


def _wmo_condition(code: int) -> str:
    if code == 0:
        return "clear"
    if code <= 3 or code in {45, 48}:
        return "cloudy"
    if 51 <= code <= 67 or 80 <= code <= 82:
        return "rain"
    if 71 <= code <= 77 or 85 <= code <= 86:
        return "snow"
    if code >= 95:
        return "storm"
    return "variable"
