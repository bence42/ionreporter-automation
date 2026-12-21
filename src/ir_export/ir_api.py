"""Ion Reporter REST API access: API token, JSON requests, file downloads and the locally cached analysis summary."""

from __future__ import annotations

import json
import logging
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Mapping
from pathlib import Path, PurePosixPath
from typing import Any, Final

logger = logging.getLogger(__name__)

type Analysis = dict[str, Any]

BASE_URL: Final = "https://ionreporter.thermofisher.com"
# Relative to the working directory, so the program is run from the folder that holds these files.
TOKEN_FILE: Final = Path("api_token")
SUMMARY_FILE: Final = Path("analyses_summary.json")
API_TIMEOUT_S: Final = 120
DOWNLOAD_TIMEOUT_S: Final = 600
CHUNK_SIZE: Final = 1 << 20


class IonReporterError(Exception):
    """Raised when the Ion Reporter API or a download fails or returns unexpected data."""


def read_token(path: Path = TOKEN_FILE) -> str:
    try:
        token = path.read_text(encoding="utf-8").strip()
    except OSError as exc:
        raise IonReporterError(f"Cannot read API token from {path}: {exc}") from exc
    if not token:
        raise IonReporterError(f"API token file {path} is empty")
    return token


def api_get(path: str, params: Mapping[str, str], token: str) -> Any:
    url = f"{BASE_URL}{path}?{urllib.parse.urlencode(params)}"
    request = urllib.request.Request(
        url,
        headers={"Authorization": token, "Content-Type": "application/x-www-form-urlencoded"},
    )
    try:
        with urllib.request.urlopen(request, timeout=API_TIMEOUT_S) as response:
            return json.loads(response.read())
    except urllib.error.HTTPError as exc:
        raise IonReporterError(f"GET {path} failed: HTTP {exc.code} {exc.reason}") from exc
    except urllib.error.URLError as exc:
        raise IonReporterError(f"GET {path} failed: {exc.reason}") from exc
    except json.JSONDecodeError as exc:
        raise IonReporterError(f"GET {path} returned invalid JSON: {exc}") from exc


def get_analysis(name: str, analysis_id: str, token: str) -> Analysis:
    details = api_get("/api/v1/analysis", {"format": "json", "name": name, "id": analysis_id}, token)
    if not isinstance(details, list) or not details or not isinstance(details[0], dict):
        raise IonReporterError(f"No analysis returned for {name} ({analysis_id})")
    return details[0]


def download(url: str, dest: Path) -> None:
    """Stream ``url`` to ``dest`` unless it exists; data goes to ``dest.part`` and is renamed on success."""
    if dest.is_file():
        logger.info("Skipping download, %s already exists", dest.name)
        return
    partial = dest.with_name(dest.name + ".part")
    try:
        with urllib.request.urlopen(url, timeout=DOWNLOAD_TIMEOUT_S) as response, partial.open("wb") as out:
            while chunk := response.read(CHUNK_SIZE):
                out.write(chunk)
        partial.replace(dest)
    except (urllib.error.URLError, OSError) as exc:
        raise IonReporterError(f"Download of {dest.name} failed: {exc}") from exc
    finally:
        partial.unlink(missing_ok=True)


def filename_from_url(url: str) -> str:
    name = PurePosixPath(urllib.parse.urlparse(url).path).name
    if not name:
        raise IonReporterError(f"Cannot derive a file name from download URL {url!r}")
    return name


def read_summary(path: Path = SUMMARY_FILE) -> list[Analysis]:
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError) as exc:
        raise IonReporterError(f"Cannot read analysis summary {path}: {exc}") from exc
    if not isinstance(data, list):
        raise IonReporterError(f"Analysis summary {path} does not contain a list")
    return [entry for entry in data if isinstance(entry, dict)]


def fetch_summary(token: str, path: Path = SUMMARY_FILE) -> list[Analysis]:
    """Download the analysis summary list from the API and save it to ``path``."""
    summary = api_get("/api/v1/analysis", {"view": "summary"}, token)
    if not isinstance(summary, list) or not all(isinstance(entry, dict) for entry in summary):
        raise IonReporterError("Analysis summary returned by the API is not a list of analyses")
    partial = path.with_name(path.name + ".part")
    try:
        partial.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
        partial.replace(path)
    except OSError as exc:
        partial.unlink(missing_ok=True)
        raise IonReporterError(f"Cannot write analysis summary {path}: {exc}") from exc
    logger.debug("Downloaded analysis summary (%d analyses) -> %s", len(summary), path)
    return summary


def load_summary(token: str, path: Path = SUMMARY_FILE) -> list[Analysis]:
    """Use the saved summary at ``path``; download it first when the file does not exist."""
    return read_summary(path) if path.exists() else fetch_summary(token, path)
