"""Auto-discover REST endpoints from root API URLs.

Flow:
  1. Read api_roots.json — a list of API root entries (base_url, description, optional auth/headers)
  2. For each root, GET the base URL to find sub-resources
  3. Use LLM to generate endpoint definitions (url template, description, params) for the most useful ones
  4. Cache the full endpoint registry to disk alongside a hash of the roots file
  5. On next load, if hash is unchanged, return cached endpoints — no LLM call needed

Cache is stored at REST_ENDPOINTS_CACHE (default: ./data/rest_endpoints_cache.json).
"""

from __future__ import annotations

import hashlib
import json
import os
from typing import Any

import requests

from backend.app.config import REST_ENDPOINTS_CACHE, REST_SERVICE_TIMEOUT
from backend.app.services.llm import llm_service

# How many endpoints to ask the LLM to generate per root API
MAX_ENDPOINTS_PER_ROOT = 10

_DISCOVERY_SYSTEM = """\
You are an API endpoint mapper. Given an API root URL, its description, and the list of \
sub-resources discovered at that root, generate endpoint definitions for the MOST USEFUL sub-endpoints.

For each endpoint produce a JSON object with these fields:
  "url"         — full URL template, use {param_name} placeholders for variable parts
  "method"      — always "GET" unless clearly a write operation
  "description" — one sentence explaining what the endpoint returns and when to use it

Return a JSON object where keys are short snake_case endpoint names and values are the endpoint objects.
Generate at most {max_count} endpoints. Focus on the most broadly useful sub-resources.
Do not include write endpoints (POST/PUT/DELETE) unless the API has no GET endpoints.
Return ONLY the JSON object, no markdown fences, no explanation.
"""


def _fingerprint(path: str) -> str:
    """SHA-256 of the file contents."""
    try:
        with open(path, "rb") as fh:
            return hashlib.sha256(fh.read()).hexdigest()
    except Exception:
        return ""


def _load_cache(cache_path: str, expected_hash: str) -> dict | None:
    """Return cached endpoints if the roots file hash still matches, else None."""
    try:
        with open(cache_path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        if data.get("_roots_hash") == expected_hash:
            endpoints = {k: v for k, v in data.items() if not k.startswith("_")}
            if endpoints:
                return endpoints
    except Exception:
        pass
    return None


def _save_cache(cache_path: str, roots_hash: str, endpoints: dict) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(cache_path)), exist_ok=True)
    payload = {"_roots_hash": roots_hash, **endpoints}
    try:
        with open(cache_path, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, indent=2)
    except Exception:
        pass


def _fetch_root(base_url: str, headers: dict | None = None, timeout: int = 10) -> Any:
    """GET the root URL. Returns parsed JSON or None."""
    try:
        resp = requests.get(base_url.rstrip("/"), timeout=timeout,
                            headers=headers or {"User-Agent": "DocuChat/1.0"})
        resp.raise_for_status()
        return resp.json()
    except Exception:
        return None


def _extract_sub_resources(root_data: Any, base_url: str) -> list[str]:
    """
    Extract sub-resource names or URLs from a root API response.

    Handles:
    - PokeAPI style: {"resource_name": "https://…/resource_name/", …}
    - JSON:API or plain list of path strings
    - OpenAPI-style {paths: {"/resource": …}}
    """
    if not root_data:
        return []

    sub = []

    if isinstance(root_data, dict):
        # OpenAPI paths block
        if "paths" in root_data and isinstance(root_data["paths"], dict):
            return list(root_data["paths"].keys())[:40]

        # PokeAPI-style: values are URL strings
        for key, val in root_data.items():
            if isinstance(val, str) and (val.startswith("http") or val.startswith("/")):
                sub.append(key)
            elif isinstance(val, dict) and "url" in val:
                sub.append(key)

    elif isinstance(root_data, list):
        for item in root_data:
            if isinstance(item, str):
                sub.append(item)
            elif isinstance(item, dict) and ("name" in item or "path" in item):
                sub.append(item.get("name") or item.get("path", ""))

    return sub[:40]  # cap to avoid overwhelming the LLM


def _llm_generate_endpoints(
    api_name: str,
    base_url: str,
    description: str,
    sub_resources: list[str],
    auth_hint: str = "",
) -> dict:
    """Ask the LLM to generate endpoint definitions for this API root."""
    sub_text = "\n".join(f"  - {r}" for r in sub_resources) if sub_resources else "  (none discovered — use your knowledge of this API)"

    prompt = (
        f"API name: {api_name}\n"
        f"Base URL: {base_url}\n"
        f"Description: {description}\n"
        f"Authentication: {auth_hint or 'none'}\n"
        f"Discovered sub-resources:\n{sub_text}\n\n"
        f"Generate the {MAX_ENDPOINTS_PER_ROOT} most useful GET endpoint definitions."
    )

    system = _DISCOVERY_SYSTEM.format(max_count=MAX_ENDPOINTS_PER_ROOT)

    try:
        raw = llm_service.chat([
            {"role": "system", "content": system},
            {"role": "user", "content": prompt},
        ])
        # Strip markdown fences if present
        import re
        raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw.strip(), flags=re.IGNORECASE)
        data = json.loads(raw)
        if isinstance(data, dict):
            # Prefix each key with api_name to avoid collisions
            return {f"{api_name}__{k}" if not k.startswith(api_name) else k: v
                    for k, v in data.items()}
    except Exception:
        pass
    return {}


def _inject_auth_fields(endpoints: dict, root_entry: dict) -> dict:
    """
    If the root entry declares auth or headers, inject them into every generated endpoint.
    Supports:
      auth: {"param": "apikey", "env": "OMDB_API_KEY"}  → api_key_env
      headers: {"User-Agent": "…"}
    """
    auth = root_entry.get("auth")
    headers = root_entry.get("headers", {})
    if not auth and not headers:
        return endpoints

    result = {}
    for name, ep in endpoints.items():
        ep = dict(ep)
        if auth:
            ep.setdefault("api_key_env", auth)
        if headers:
            ep.setdefault("headers", headers)
        result[name] = ep
    return result


def discover_from_roots(roots: list[dict]) -> dict:
    """
    Run discovery for each root entry and return a merged endpoint registry.

    Each root entry:
      {
        "name": "pokeapi",
        "base_url": "https://pokeapi.co/api/v2/",
        "description": "Pokémon data API",
        "auth": null,           // optional — {"param": "apikey", "env": "OMDB_API_KEY"}
        "headers": {}           // optional extra request headers
      }
    """
    all_endpoints: dict = {}

    for root in roots:
        name = root.get("name", "api")
        base_url = root.get("base_url", "").strip()
        description = root.get("description", "")
        headers = root.get("headers", {})
        auth = root.get("auth")
        auth_hint = (f"API key via query param '{auth['param']}' "
                     f"(env var: {auth['env']})" if auth else "none")

        if not base_url:
            continue

        root_data = _fetch_root(base_url, headers=headers or None, timeout=REST_SERVICE_TIMEOUT)
        sub_resources = _extract_sub_resources(root_data, base_url)

        generated = _llm_generate_endpoints(name, base_url, description, sub_resources, auth_hint)
        generated = _inject_auth_fields(generated, root)
        all_endpoints.update(generated)

    return all_endpoints


def load_roots_file(path: str) -> list[dict] | None:
    """Load and validate a roots JSON file. Returns list of root entries or None."""
    abs_path = path if os.path.isabs(path) else os.path.join(os.getcwd(), path)
    if not os.path.isfile(abs_path):
        return None
    try:
        with open(abs_path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        if isinstance(data, list) and data:
            return data
    except Exception:
        pass
    return None


def get_endpoints_from_roots(roots_file: str) -> dict | None:
    """
    Main entry point: load roots, check cache, discover if needed, return endpoint dict.
    Returns None if roots_file is unset or invalid.
    """
    roots = load_roots_file(roots_file)
    if not roots:
        return None

    roots_hash = _fingerprint(
        roots_file if os.path.isabs(roots_file) else os.path.join(os.getcwd(), roots_file)
    )
    cache_path = (REST_ENDPOINTS_CACHE if os.path.isabs(REST_ENDPOINTS_CACHE)
                  else os.path.join(os.getcwd(), REST_ENDPOINTS_CACHE))

    # Return cached result if still valid
    cached = _load_cache(cache_path, roots_hash)
    if cached:
        return cached

    # Run discovery (makes HTTP + LLM calls)
    endpoints = discover_from_roots(roots)
    if endpoints:
        _save_cache(cache_path, roots_hash, endpoints)
    return endpoints or None
