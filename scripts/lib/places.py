# Copyright © 2026 Isaac Mateo Sarzosa Valencia and contributors.
# SPDX-License-Identifier: GPL-3.0-or-later
"""Saved places for the location tag, by name.

They live in .env as POST_PLACES (base64 of a JSON list: a shell also reads that file), so backups
carry them. A place has a Facebook Page ID (Instagram and Facebook), a Threads location ID, or both.
Meta lets a connected channel read only the Pages its owner manages, so other places are typed by hand."""
import base64
import json
import math

import pmlib

LIMIT = 50
GRAPH = "https://graph.facebook.com/v25.0/"


def key(place):
    return place["id"] or "t" + place["threads_id"]


def _coordinate(value, limit):
    if value is None or value == "":
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or abs(value) > limit:
        raise pmlib.PMError("The position is not valid. / La posición no es válida.")
    return round(float(value), 6)


def clean(payload):
    """A validated place, from the window or from storage."""
    name, address = (" ".join(str(payload.get(field) or "").split()) for field in ("name", "address"))
    if not name or len(name) > 80 or not name.isprintable():
        raise pmlib.PMError("Name this place, with up to 80 characters. / Ponle un nombre a este lugar, de hasta 80 caracteres.")
    place = {"id": pmlib.location_id(payload.get("id")), "threads_id": pmlib.location_id(payload.get("threads_id")),
             "name": name, "address": address[:160],
             "lat": _coordinate(payload.get("lat"), 90), "lon": _coordinate(payload.get("lon"), 180)}
    if not place["id"] and not place["threads_id"]:
        raise pmlib.PMError("Enter the place's Facebook Page ID. / Ingresa el ID de la página de Facebook del lugar.")
    if place["lat"] is None or place["lon"] is None:
        place["lat"] = place["lon"] = None
    return place


def load(env):
    """Saved places; a damaged entry is skipped, never fatal."""
    raw = env.get("POST_PLACES", "")
    try:
        items = json.loads(base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4))) if raw else []
    except ValueError:
        return []
    result = []
    for item in items if isinstance(items, list) else []:
        try:
            place = clean(item)
        except (pmlib.PMError, AttributeError):
            continue
        if key(place) not in {key(other) for other in result}:
            result.append(place)
    return result


def encode(places):
    if len(places) > LIMIT:
        raise pmlib.PMError("Keep up to 50 places. / Guarda hasta 50 lugares.")
    text = json.dumps(places, ensure_ascii=False, separators=(",", ":"))
    return base64.urlsafe_b64encode(text.encode()).decode().rstrip("=") if places else ""


def book(env):
    """Places for the pickers. A default set by ID alone is listed too, without a name."""
    places = load(env)
    try:
        default = {"id": pmlib.location_id(env.get("POST_LOCATION_ID")),
                   "threads_id": pmlib.location_id(env.get("THREADS_LOCATION_ID"))}
    except pmlib.PMError:
        default = {"id": "", "threads_id": ""}
    chosen = key(default) if any(default.values()) else ""
    if chosen:
        match = next((place for place in places if key(place) == chosen), None)
        if match is None:
            places.insert(0, dict(default, name="", address="", lat=None, lon=None))
        else:
            match["threads_id"] = match["threads_id"] or default["threads_id"]
    return {"places": [dict(place, key=key(place)) for place in places], "default_place": chosen,
            "threads_location_enabled": pmlib.threads_location_enabled(env)}


def name_for(env, identifier):
    return next((place["name"] for place in load(env) if identifier in (place["id"], place["threads_id"])), "")


def _tokens(env):
    rows = pmlib.psql('SELECT "providerIdentifier", token FROM "Integration" WHERE "deletedAt" IS NULL '
                      'AND disabled=false AND "providerIdentifier" IN (\'facebook\',\'instagram\');', env)
    # Instagram stores the Page token and the user token together.
    return [(row[0], [part for part in row[1].split("___") if len(part) >= 20]) for row in rows if len(row) == 2]


def _read(path, token):
    code, body = pmlib.http("GET", GRAPH + path, headers={"Authorization": "Bearer " + token}, timeout=12)
    return body if code == 200 and isinstance(body, dict) else None


def _page(item):
    where = item.get("location") if isinstance(item.get("location"), dict) else {}
    parts = [str(where[field]) for field in ("street", "city", "country") if where.get(field)]
    return {"id": str(item.get("id", "")), "threads_id": "", "name": str(item.get("name", ""))[:80],
            "address": ", ".join(parts)[:160], "lat": where.get("latitude"), "lon": where.get("longitude"),
            "has_address": bool(parts)}


def pages(env):
    """Facebook Pages the connected channels manage. Read-only."""
    found = {}
    for provider, tokens in _tokens(env):
        if not tokens:
            continue
        items = [_read("me?fields=id,name,location", tokens[0])]
        if provider == "instagram":
            items += (_read("me/accounts?fields=id,name,location&limit=100", tokens[-1]) or {}).get("data", [])
        for item in items:
            page = _page(item) if isinstance(item, dict) else {}
            # A Page without an address is listed so the window can say why it is not usable.
            if page.get("id", "").isdigit() and page["name"] and (page["has_address"] or page["id"] not in found):
                found[page["id"]] = page
    return {"pages": sorted(found.values(), key=lambda page: page["name"].lower())}


def check(env, identifier):
    """What Meta says about one Page, or None when it can't be read (most Pages you don't manage)."""
    try:
        for token in dict.fromkeys(token for _, tokens in _tokens(env) for token in tokens):
            item = _read(identifier + "?fields=id,name,location", token)
            if item and item.get("name"):
                return _page(item)
    except (pmlib.PMError, OSError):
        pass
    return None
