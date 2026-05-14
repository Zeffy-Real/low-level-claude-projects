"""Weather query tool using wttr.in (free, no API key)."""

from __future__ import annotations

import httpx
from loguru import logger

from tools import registry


@registry.register(
    name="get_weather",
    description="Get current weather and forecast for a location. Provide city name (e.g., 'Beijing' or 'London,UK').",
    cache_ttl=300.0,
    timeout=10.0,
)
async def get_weather(location: str) -> str:
    logger.info("Fetching weather for: {}", location)
    url = f"https://wttr.in/{location}?format=j1"
    headers = {"User-Agent": "curl/8.0"}

    async with httpx.AsyncClient(timeout=8.0) as client:
        resp = await client.get(url, headers=headers)
        resp.raise_for_status()
        data = resp.json()

    current = data.get("current_condition", [{}])[0]
    temp = current.get("temp_C", "N/A")
    feels = current.get("FeelsLikeC", "N/A")
    humidity = current.get("humidity", "N/A")
    desc = current.get("weatherDesc", [{}])[0].get("value", "N/A")
    wind = current.get("windspeedKmph", "N/A")
    obs_time = current.get("observation_time", "N/A")

    forecast = data.get("weather", [])[1:4]  # Next 3 days
    forecast_lines = []
    for day in forecast:
        date = day.get("date", "")
        max_t = day.get("maxtempC", "")
        min_t = day.get("mintempC", "")
        desc_day = day.get("hourly", [{}])[0].get("weatherDesc", [{}])[0].get("value", "")
        forecast_lines.append(f"  {date}: {min_t}~{max_t}°C, {desc_day}")

    output = (
        f"Weather in {location}:\n"
        f"  Current: {desc}, {temp}°C (feels like {feels}°C)\n"
        f"  Humidity: {humidity}%\n"
        f"  Wind: {wind} km/h\n"
        f"  Observed: {obs_time}\n"
    )
    if forecast_lines:
        output += "  Forecast:\n" + "\n".join(forecast_lines[:3])

    return output
