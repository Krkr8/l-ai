"""The weather of a place, from Open-Meteo: free, without an account, and it hears only the name of the place."""

from datetime import date, datetime
from typing import Any

from .. import dates
from . import NotThere

PLACES = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST = "https://api.open-meteo.com/v1/forecast"
FAR = 10  # days ahead that are worth something
SKY = {  # as the World Meteorological Organization numbers it
    0: "clear", 1: "mostly clear", 2: "partly cloudy", 3: "overcast", 45: "fog", 48: "freezing fog",
    51: "light drizzle", 53: "drizzle", 55: "heavy drizzle", 56: "freezing drizzle", 57: "freezing drizzle",
    61: "light rain", 63: "rain", 65: "heavy rain", 66: "freezing rain", 67: "freezing rain", 71: "light snow",
    73: "snow", 75: "heavy snow", 77: "snow grains", 80: "light showers", 81: "showers", 82: "heavy showers",
    85: "snow showers", 86: "heavy snow showers", 95: "thunderstorm", 96: "thunderstorm with hail",
    99: "thunderstorm with heavy hail",
}  # fmt: skip


async def look(place: str, day: str = "", home: str = "", patience: float = 20) -> str:
    """[home] stands in the place of both servers, for the tests."""
    import httpx2

    wanted = None
    if day:
        try:
            wanted = date.fromisoformat(day[:10])
        except ValueError as error:
            raise NotThere(f"{day[:40]!r} is no day. Write it as YYYY-MM-DD.") from error
    async with httpx2.AsyncClient(timeout=patience) as http:
        try:
            found = await _place(http, home, place)
            values = {
                "latitude": found["latitude"], "longitude": found["longitude"], "timezone": "auto",
                "forecast_days": FAR,
                "current": "temperature_2m,apparent_temperature,weather_code,wind_speed_10m,relative_humidity_2m",
                "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,"
                "precipitation_sum,wind_speed_10m_max,sunrise,sunset",
                "hourly": "temperature_2m,precipitation_probability,weather_code",
            }  # fmt: skip
            answer = await http.get(f"{home}/forecast" if home else FORECAST, params=values)
            answer.raise_for_status()
            said = answer.json()
            return _told(found, said, wanted)
        except (httpx2.HTTPError, ValueError, KeyError, IndexError, TypeError) as error:
            raise NotThere("The weather service can't be reached right now.") from error


async def _place(http: Any, home: str, place: str) -> dict[str, Any]:
    name = " ".join(place.split())
    tries = [name, *([name.split(",")[0].strip()] if "," in name else [])]
    for one in tries:
        language = "ar" if any("\u0600" <= letter <= "\u06ff" for letter in one) else "en"
        answer = await http.get(
            f"{home}/places" if home else PLACES, params={"name": one, "count": 5, "language": language}
        )
        answer.raise_for_status()
        if results := answer.json().get("results"):
            rest = [word.strip().casefold() for word in name.split(",")[1:]]
            fits = [
                it for it in results
                if any(word in str(it.get(key, "")).casefold() for word in rest
                       for key in ("country", "admin1", "country_code"))
            ]  # fmt: skip
            return dict((fits or results)[0])
    raise NotThere(
        f"No place called {name[:60]!r} was found. Try its English name, or a larger town near it, or ask the person."
    )


def _told(place: dict[str, Any], said: dict[str, Any], wanted: date | None) -> str:
    where = ", ".join(dict.fromkeys(str(place[key]) for key in ("name", "admin1", "country") if place.get(key)))
    now, daily, hourly = said["current"], said["daily"], said["hourly"]
    today = datetime.fromisoformat(now["time"]).date()
    days = [date.fromisoformat(one) for one in daily["time"]]
    lines = [f"Weather in {where} (from Open-Meteo.com, temperatures in °C)"]
    if wanted is None or wanted == today:
        lines.append(
            f"Now, at {now['time'][11:16]} there: {now['temperature_2m']:.0f}°, feels like "
            f"{now['apparent_temperature']:.0f}°, {_sky(now['weather_code'])}, wind {now['wind_speed_10m']:.0f} km/h, "
            f"humidity {now['relative_humidity_2m']:.0f}%"
        )
    if wanted and wanted not in days:
        raise NotThere(f"The forecast only reaches from {days[0]} to {days[-1]}.")
    for at, day in enumerate(days):
        if (wanted and day != wanted) or (not wanted and at > 6):
            continue
        name = "Today, " if day == today else "Tomorrow, " if (day - today).days == 1 else ""
        low, high = daily["temperature_2m_min"][at], daily["temperature_2m_max"][at]
        wet = _or(daily["precipitation_probability_max"][at])
        lines.append(
            f"{name}{dates.named(day)}: {low:.0f}° to {high:.0f}°, {_sky(daily['weather_code'][at])}, "
            f"chance of rain or snow {wet}%"
            f" ({daily['precipitation_sum'][at] or 0:.0f} mm), wind up to {daily['wind_speed_10m_max'][at]:.0f} km/h"
        )
        if wanted:
            lines.append(f"Sunrise {daily['sunrise'][at][11:16]}, sunset {daily['sunset'][at][11:16]}")
            for hour, when in enumerate(hourly["time"]):
                if when.startswith(str(wanted)) and int(when[11:13]) % 3 == 0:
                    warm, sky = hourly["temperature_2m"][hour], _sky(hourly["weather_code"][hour])
                    wet = _or(hourly["precipitation_probability"][hour])
                    lines.append(f"- {when[11:16]}: {warm:.0f}°, {sky}, rain or snow {wet}%")
    return "\n".join(lines)


def _sky(code: Any) -> str:
    return SKY.get(code, "unknown")


def _or(value: Any) -> str:
    return "?" if value is None else f"{value:.0f}"
