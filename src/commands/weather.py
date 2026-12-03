import os
from datetime import datetime

import requests

import config  # noqa: F401  (loads .env)


API_KEY = os.getenv("OPENWEATHER_API_KEY")
BASE = "https://api.openweathermap.org/data/2.5"


def get_weather(location=None):
    location = location or config.LOCATION

    if not API_KEY:
        return "I don't have a weather API key yet. Add OPENWEATHER_API_KEY to the .env file."

    params = {"q": location, "units": "metric", "appid": API_KEY}

    try:
        data = requests.get(f"{BASE}/weather", params=params, timeout=10).json()
    except requests.RequestException:
        return "I couldn't reach the weather service."

    # OpenWeather returns "cod" as a string on errors and an int on success.
    if str(data.get("cod")) != "200":
        if str(data.get("cod")) == "404":
            return f"I couldn't find the location {location}."
        return "The weather service returned an error."

    description = data["weather"][0]["description"]
    temperature = round(data["main"]["temp"])
    feels_like = round(data["main"]["feels_like"])
    high = round(data["main"]["temp_max"])
    low = round(data["main"]["temp_min"])

    rainfall = 0
    try:
        forecast = requests.get(f"{BASE}/forecast", params=params, timeout=10).json()
        today = datetime.now().date()
        for entry in forecast.get("list", []):
            if datetime.fromtimestamp(entry["dt"]).date() == today:
                rainfall += entry.get("rain", {}).get("3h", 0)
    except requests.RequestException:
        pass

    return (
        f"It's {temperature} degrees in {location.title()} with {description}, "
        f"feels like {feels_like}. "
        f"Today's high is {high} and the low is {low}. "
        f"About {round(rainfall, 1)} millimetres of rain is expected today."
    )
