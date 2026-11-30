"""Present the account's assignable voices and versioned Spanish descriptions."""

import hashlib
import json
import re
from pathlib import Path
from urllib.parse import urlsplit

TRANSLATIONS = json.loads(Path(__file__).with_name("voice_descriptions_es.json").read_text(encoding="utf-8"))
LANGUAGE = re.compile(r"[a-z]{2,3}(?:-[a-z]{4})?(?:-[a-z]{2}|-[0-9]{3})?")


def language_code(value):
    code = str(value or "").strip().replace("_", "-").lower()
    return code if LANGUAGE.fullmatch(code) else ""


def preview_url(value):
    if not isinstance(value, str):
        return None
    value = value.strip()
    try:
        parsed = urlsplit(value)
        return value if parsed.scheme == "https" and parsed.hostname and not parsed.username and not parsed.password else None
    except ValueError:
        return None


def voice_card(voice):
    labels = voice.get("labels") or {}
    languages = {}
    for item in voice.get("verified_languages") or []:
        code = language_code(item.get("language"))
        if not code:
            continue
        locale = language_code(item.get("locale"))
        accent = str(item.get("accent") or "").strip()
        key = (code, locale, accent.lower())
        variant = languages.setdefault(key, {"language": code, "locale": locale, "accent": accent})
        sample = preview_url(item.get("preview_url"))
        if sample and not variant.get("previewUrl"):
            variant["previewUrl"] = sample
    primary = language_code(labels.get("language"))
    if primary and not any(item["language"] == primary for item in languages.values()):
        accent = str(labels.get("accent") or "").strip()
        languages[(primary, "", accent.lower())] = {"language": primary, "locale": "", "accent": accent}
    entries = sorted(languages.values(), key=lambda item: item["language"] != primary)
    description = str(voice.get("description") or "").strip()
    version = hashlib.sha256(description.encode()).hexdigest() if description else ""
    return {
        "id": voice["voice_id"],
        "name": voice["name"],
        "languages": entries,
        "description": description or None,
        "descriptionEs": TRANSLATIONS.get(voice["voice_id"], {}).get(version),
        "labels": {key: str(labels[key]) for key in ("age", "gender", "descriptive", "use_case") if labels.get(key)},
        "previewUrl": preview_url(voice.get("preview_url")),
    }
