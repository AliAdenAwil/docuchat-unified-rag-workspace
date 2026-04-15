"""Natural language to REST service — generic endpoint registry with multi-type execution."""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote

import requests

from backend.app.config import REST_SERVICE_TIMEOUT, REST_ENDPOINTS_FILE, OMDB_API_KEY, API_ROOTS_FILE
from backend.app.services.llm import llm_service

# ---------------------------------------------------------------------------
# Default endpoint registry
#
# Special fields (stripped before sending to LLM):
#   weather_url   — second URL used after geocoding (triggers two-step weather flow)
#   api_key_env   — {"param": "<query_param_name>", "env": "<ENV_VAR>"}
#   headers       — dict of extra request headers
#
# Each API group covers the most useful sub-endpoints of that API.
# ---------------------------------------------------------------------------
DEFAULT_ENDPOINTS: dict[str, dict] = {

    # ── Pokémon (PokeAPI, no key) ─────────────────────────────────────────
    "find_pokemon_by_name": {
        "url": "https://pokeapi.co/api/v2/pokemon/{name}",
        "method": "GET",
        "description": "Get a Pokémon's stats, types, and abilities by name (e.g. pikachu, charizard)",
    },
    "find_pokemon_by_id": {
        "url": "https://pokeapi.co/api/v2/pokemon/{id}",
        "method": "GET",
        "description": "Get a Pokémon by its numeric Pokédex id",
    },
    "find_pokemon_ability": {
        "url": "https://pokeapi.co/api/v2/ability/{name}",
        "method": "GET",
        "description": "Get details about a Pokémon ability by name (e.g. overgrow, blaze)",
    },
    "find_pokemon_move": {
        "url": "https://pokeapi.co/api/v2/move/{name}",
        "method": "GET",
        "description": "Get details about a Pokémon move/attack by name (e.g. flamethrower, surf)",
    },
    "find_pokemon_by_type": {
        "url": "https://pokeapi.co/api/v2/type/{type}",
        "method": "GET",
        "description": "List all Pokémon of a given type (e.g. fire, water, electric, psychic)",
    },

    # ── Weather (Open-Meteo, no key, two-step: geocode → forecast) ────────
    "get_current_weather": {
        "url": "https://geocoding-api.open-meteo.com/v1/search?name={city}&count=1&format=json",
        "weather_url": (
            "https://api.open-meteo.com/v1/forecast"
            "?latitude={latitude}&longitude={longitude}"
            "&current_weather=true"
            "&hourly=temperature_2m,precipitation,windspeed_10m"
            "&daily=temperature_2m_max,temperature_2m_min,precipitation_sum,weathercode"
            "&forecast_days=7&timezone=auto"
        ),
        "method": "GET",
        "description": "Get current weather and 7-day forecast for a city, including hourly temperature and precipitation",
    },
    "get_air_quality": {
        "url": "https://geocoding-api.open-meteo.com/v1/search?name={city}&count=1&format=json",
        "weather_url": (
            "https://air-quality-api.open-meteo.com/v1/air-quality"
            "?latitude={latitude}&longitude={longitude}"
            "&hourly=pm10,pm2_5,european_aqi"
            "&forecast_days=1&timezone=auto"
        ),
        "method": "GET",
        "description": "Get current air quality index and PM2.5/PM10 levels for a city",
    },

    # ── Movies & TV (OMDb, free API key — set OMDB_API_KEY in .env) ───────
    "find_movie_by_title": {
        "url": "https://www.omdbapi.com/?t={title}&type=movie&plot=full",
        "method": "GET",
        "description": "Find a single movie by title, returns full plot, cast, ratings, awards",
        "api_key_env": {"param": "apikey", "env": "OMDB_API_KEY"},
    },
    "find_tv_show_by_title": {
        "url": "https://www.omdbapi.com/?t={title}&type=series&plot=full",
        "method": "GET",
        "description": "Find a TV show or series by title, returns full plot, cast, and ratings",
        "api_key_env": {"param": "apikey", "env": "OMDB_API_KEY"},
    },
    "find_tv_episode": {
        "url": "https://www.omdbapi.com/?t={title}&type=series&Season={season}&Episode={episode}",
        "method": "GET",
        "description": "Get a specific episode of a TV show by title, season number, and episode number",
        "api_key_env": {"param": "apikey", "env": "OMDB_API_KEY"},
    },
    "search_titles": {
        "url": "https://www.omdbapi.com/?s={query}&type={type}",
        "method": "GET",
        "description": (
            "Search for multiple movies or TV shows matching a query. "
            "type must be 'movie', 'series', or 'episode'. "
            "Use this when the user wants a list of results rather than one specific title."
        ),
        "api_key_env": {"param": "apikey", "env": "OMDB_API_KEY"},
    },
    "find_by_imdb_id": {
        "url": "https://www.omdbapi.com/?i={imdbid}&plot=full",
        "method": "GET",
        "description": "Look up any movie, series, or episode directly by its IMDb ID (e.g. tt0816692)",
        "api_key_env": {"param": "apikey", "env": "OMDB_API_KEY"},
    },

    # ── Music (MusicBrainz, no key, User-Agent header required) ──────────
    "search_artist": {
        "url": "https://musicbrainz.org/ws/2/artist/?query={artist}&fmt=json&limit=5",
        "method": "GET",
        "description": "Search for a music artist or band by name",
        "headers": {"User-Agent": "DocuChat/1.0 (open-source; contact via GitHub)"},
    },
    "search_recording": {
        "url": "https://musicbrainz.org/ws/2/recording/?query={title}&fmt=json&limit=5",
        "method": "GET",
        "description": "Search for a song or recording by title only (use search_recording_by_artist when the artist is known)",
        "headers": {"User-Agent": "DocuChat/1.0 (open-source; contact via GitHub)"},
    },
    "search_recording_by_artist": {
        "url": "https://musicbrainz.org/ws/2/recording/?query=recording:{title}+AND+artist:{artist}&fmt=json&limit=5",
        "method": "GET",
        "description": "Search for a specific song by both title and artist name (use this when both are known)",
        "headers": {"User-Agent": "DocuChat/1.0 (open-source; contact via GitHub)"},
    },
    "search_album": {
        "url": "https://musicbrainz.org/ws/2/release/?query={title}&fmt=json&limit=5",
        "method": "GET",
        "description": "Search for a music album or release by title",
        "headers": {"User-Agent": "DocuChat/1.0 (open-source; contact via GitHub)"},
    },
    "search_albums_by_artist": {
        "url": "https://musicbrainz.org/ws/2/release/?query=artist:{artist}&fmt=json&limit=10",
        "method": "GET",
        "description": "List albums or releases by a specific artist name",
        "headers": {"User-Agent": "DocuChat/1.0 (open-source; contact via GitHub)"},
    },
}

_INTERNAL_FIELDS = {"weather_url", "api_key_env", "headers"}


def _load_endpoints() -> dict:
    """
    Load endpoint definitions using the following priority:
      1. REST_ENDPOINTS_FILE — explicit JSON file of endpoint definitions (highest priority)
      2. API_ROOTS_FILE      — auto-discover endpoints from root API URLs via LLM
      3. DEFAULT_ENDPOINTS   — built-in registry (fallback)
    """
    # 1. Explicit endpoints file
    if REST_ENDPOINTS_FILE:
        path = (REST_ENDPOINTS_FILE if os.path.isabs(REST_ENDPOINTS_FILE)
                else os.path.join(os.getcwd(), REST_ENDPOINTS_FILE))
        if os.path.isfile(path):
            try:
                with open(path, "r", encoding="utf-8") as fh:
                    data = json.load(fh)
                if isinstance(data, dict) and data:
                    return data
            except Exception:
                pass

    # 2. Auto-discovery from root API URLs
    if API_ROOTS_FILE:
        try:
            from backend.app.services.api_discovery import get_endpoints_from_roots
            discovered = get_endpoints_from_roots(API_ROOTS_FILE)
            if discovered:
                return discovered
        except Exception:
            pass

    # 3. Built-in defaults
    return DEFAULT_ENDPOINTS


def _url_param_names(template: str) -> list[str]:
    return re.findall(r"\{(\w+)\}", template)


def _fill_url(template: str, params: dict[str, Any]) -> str:
    """Fill URL template, URL-encoding param values to handle spaces and special characters."""
    encoded = {k: quote(str(v), safe="") for k, v in params.items()}
    missing = [p for p in _url_param_names(template) if p not in encoded]
    if missing:
        raise ValueError(f"Missing required parameter(s): {', '.join(missing)}")
    return template.format(**encoded)


@dataclass
class RESTResponse:
    response: str
    endpoint: str | None = None
    data: dict[str, Any] | list[Any] | None = None
    error: str | None = None


class RESTService:
    def __init__(self) -> None:
        self.timeout = REST_SERVICE_TIMEOUT
        self.endpoint_metadata = _load_endpoints()

    # ------------------------------------------------------------------
    # Endpoint selection
    # ------------------------------------------------------------------

    def _llm_facing_meta(self) -> dict:
        """Return endpoint metadata safe for the LLM — no internal fields, includes param hints."""
        result = {}
        for name, meta in self.endpoint_metadata.items():
            params = _url_param_names(meta.get("url", ""))
            result[name] = {
                "description": meta.get("description", ""),
                "method": meta.get("method", "GET"),
                "params_required": params,
            }
        return result

    def _choose_endpoint(self, messages: list[dict]) -> dict:
        """Use LLM function calling (or JSON fallback) to pick the best endpoint and params."""
        meta_json = json.dumps(self._llm_facing_meta(), indent=2)
        system_prompt = (
            "You are a REST routing assistant. Choose the best endpoint for the user's request "
            "and extract ALL required parameters from the message. "
            "Return JSON with keys: endpoint_name (string) and params (object with all required params). "
            "Use only the listed endpoints. Extract parameter values from the user's message.\n\n"
            f"Available endpoints:\n{meta_json}"
        )

        # Try function calling via tools
        tools = [{
            "type": "function",
            "function": {
                "name": "select_endpoint",
                "description": "Select the best REST endpoint and extract its parameters",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "endpoint_name": {"type": "string", "description": "Name of the endpoint to call"},
                        "params": {"type": "object", "description": "Parameter values extracted from the user message"},
                    },
                    "required": ["endpoint_name", "params"],
                },
            },
        }]
        from backend.app.services.llm import llm_service as _llm
        tool_result = _llm.chat_with_tools(
            [{"role": "system", "content": system_prompt}, *messages], tools
        )
        if tool_result and tool_result.get("endpoint_name") in self.endpoint_metadata:
            return {"endpoint_name": tool_result["endpoint_name"], "params": tool_result.get("params", {})}

        # Fallback: plain JSON prompt
        try:
            raw = llm_service.chat([{"role": "system", "content": system_prompt}, *messages])
            raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw.strip(), flags=re.IGNORECASE)
            data = json.loads(raw)
            if data.get("endpoint_name") in self.endpoint_metadata:
                return {"endpoint_name": data["endpoint_name"], "params": data.get("params", {})}
        except Exception:
            pass

        raise ValueError("Could not determine which endpoint to call for this request.")

    # ------------------------------------------------------------------
    # Request execution
    # ------------------------------------------------------------------

    def _inject_api_key(self, url: str, endpoint: dict) -> str:
        key_cfg = endpoint.get("api_key_env")
        if not key_cfg:
            return url
        env_name = key_cfg.get("env", "")
        param_name = key_cfg.get("param", "apikey")
        api_key = os.getenv(env_name, "") or (OMDB_API_KEY if env_name == "OMDB_API_KEY" else "")
        if not api_key:
            return url
        sep = "&" if "?" in url else "?"
        return f"{url}{sep}{param_name}={api_key}"

    def _execute_request(self, endpoint_name: str, params: dict) -> Any:
        endpoint = self.endpoint_metadata[endpoint_name]
        extra_headers = endpoint.get("headers", {})

        # Two-step weather / air-quality pipeline
        if "weather_url" in endpoint:
            city = params.get("city", "")
            geocode_url = _fill_url(endpoint["url"], {"city": city})
            geo_resp = requests.get(geocode_url, timeout=self.timeout, headers=extra_headers)
            geo_resp.raise_for_status()
            places = geo_resp.json().get("results", [])
            if not places:
                raise ValueError(f"Location not found: {city!r}")
            lat, lon = places[0]["latitude"], places[0]["longitude"]
            tz = places[0].get("timezone", "auto")
            weather_url = endpoint["weather_url"].format(latitude=lat, longitude=lon, timezone=tz)
            w_resp = requests.get(weather_url, timeout=self.timeout)
            w_resp.raise_for_status()
            payload = w_resp.json()
            payload["_location"] = {"name": places[0].get("name", city),
                                    "country": places[0].get("country", ""),
                                    "latitude": lat, "longitude": lon}
            return payload

        # Normal single-step call
        url = _fill_url(endpoint["url"], params)
        url = self._inject_api_key(url, endpoint)
        resp = requests.get(url, timeout=self.timeout, headers=extra_headers)
        resp.raise_for_status()
        return self._trim_payload(resp.json())

    def _trim_payload(self, payload: Any) -> Any:
        """Remove high-volume, low-value fields (Pokémon sprites, move lists, etc.)."""
        if not isinstance(payload, dict):
            return payload
        drop = {"sprites", "game_indices", "moves", "past_abilities",
                "held_items", "past_stats", "past_types", "location_area_encounters"}
        trimmed = {k: v for k, v in payload.items() if k not in drop}
        # Trim very long pokemon type lists to first 20
        if "pokemon" in trimmed and isinstance(trimmed["pokemon"], list):
            trimmed["pokemon"] = trimmed["pokemon"][:20]
        return trimmed

    # ------------------------------------------------------------------
    # Natural language response
    # ------------------------------------------------------------------

    def _nl_summary(self, messages: list[dict], endpoint_name: str, payload: Any) -> str:
        user_question = messages[-1].get("content", "") if messages else ""
        endpoint_desc = self.endpoint_metadata.get(endpoint_name, {}).get("description", endpoint_name)
        preview = json.dumps(payload, default=str)
        if len(preview) > 3000:
            preview = preview[:3000] + "..."
        nl_messages = [
            {
                "role": "system",
                "content": (
                    "You are an assistant that called a REST API on behalf of the user. "
                    "Answer the user's question in plain, conversational natural language. "
                    "Highlight the most relevant and interesting fields. Do not dump raw JSON. Be concise."
                ),
            },
            {
                "role": "user",
                "content": (
                    f"Question: {user_question}\n"
                    f"Endpoint used: {endpoint_desc}\n"
                    f"API response: {preview}"
                ),
            },
        ]
        try:
            return llm_service.chat(nl_messages)
        except Exception:
            if isinstance(payload, dict) and "name" in payload:
                return f"{payload['name']} retrieved successfully."
            return "Request completed."

    # ------------------------------------------------------------------
    # Public interface
    # ------------------------------------------------------------------

    def chat(self, messages: list[dict]) -> RESTResponse:
        try:
            choice = self._choose_endpoint(messages)
        except Exception as exc:
            return RESTResponse(response=f"Could not select an endpoint: {exc}", error=str(exc))

        endpoint_name = choice["endpoint_name"]
        params = choice.get("params", {})

        try:
            payload = self._execute_request(endpoint_name, params)
        except Exception as exc:
            return RESTResponse(
                response=f"API request failed: {exc}",
                endpoint=endpoint_name,
                error=str(exc),
            )

        summary = self._nl_summary(messages, endpoint_name, payload)
        return RESTResponse(response=summary, endpoint=endpoint_name, data=payload)


rest_service = RESTService()
