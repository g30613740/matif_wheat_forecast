"""Import dated wheat and corn balance sheets from the USDA WASDE archive."""

import argparse
import json
import re
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime
from pathlib import Path
from urllib.parse import urlsplit
from zipfile import BadZipFile

import requests
from xlrd import XLRDError

from wheat.collectors.download import download
from wheat.config import RAW_DATA_DIR, WASDE_ARCHIVE_URL
from wheat.db.schema import DB_PATH
from wheat.db.wasde import Vintage, store_wasde
from wheat.parsers.wasde import Balance, read_report

_FORMATS = {".xlsx": 0, ".xls": 1, ".txt": 2}
_REPORT_NAME = re.compile(r"(?:wasde[-_0-9]+|latest)", re.IGNORECASE)
_SERIES_IDS = {"wheat_stocks_to_use", "corn_stocks_to_use"}


def _archive_releases(raw_dir: Path, refresh: bool) -> Iterator[dict]:
    def page(number: int) -> dict:
        url = f"{WASDE_ARCHIVE_URL}?page={number}"
        return json.loads(
            download(
                url, raw_dir / "index" / f"{number}.json", refresh=refresh
            ).read_bytes()
        )

    first = page(0)
    yield from first["results"]
    for number in range(1, first["pager"]["total_pages"]):
        yield from page(number)["results"]


def _report_files(release: dict, raw_dir: Path) -> list[tuple[str, Path]]:
    options = []
    day = release["release_datetime"][:10]
    for url in release["files"]:
        name = Path(urlsplit(url).path)
        suffix = name.suffix.lower()
        if suffix not in _FORMATS or name.stem.lower() == "readme":
            continue
        # A release can contain both the full report and commodity-specific attachments.
        canonical = bool(_REPORT_NAME.fullmatch(name.stem))
        path = (
            raw_dir
            / "reports"
            / f"{day}-{release['id']}-{name.parent.name}-{name.name}"
        )
        options.append((not path.is_file(), not canonical, _FORMATS[suffix], url, path))
    return [(url, path) for _, _, _, url, path in sorted(options)]


def _read_release(
    issued_on: date, options: list[tuple[str, Path]]
) -> tuple[str, list[Balance]] | str:
    errors = []
    for url, path in options:
        try:
            rows = read_report(download(url, path), issued_on)
        except (
            requests.RequestException,
            OSError,
            ValueError,
            BadZipFile,
            XLRDError,
        ) as error:
            errors.append(f"{url}: {error}")
            continue
        present = {row.series_id for row in rows}
        projected = {row.series_id for row in rows if row.status == "projected"}
        keys = {(row.series_id, row.crop_year) for row in rows}
        if present == projected == _SERIES_IDS and len(rows) == len(keys):
            return url, rows
    return "\n".join(errors)


def collect_wasde(
    raw_dir: Path, db_path: Path, *, refresh_index: bool = False
) -> tuple[int, int, int]:
    now = datetime.now(UTC)
    loaded_at = now.replace(tzinfo=None).isoformat(sep=" ", timespec="microseconds")
    releases = []
    for release in _archive_releases(raw_dir, refresh_index):
        issued_on = date.fromisoformat(release["release_datetime"][:10])
        if issued_on <= now.date() and (options := _report_files(release, raw_dir)):
            releases.append((issued_on, options))
    if not releases:
        raise ValueError("The WASDE catalogue has no Excel or text reports")

    vintages = []
    parsed = {}
    skipped = 0
    issue_dates, report_options = zip(*releases, strict=True)
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = pool.map(_read_release, issue_dates, report_options)
        for issued_on, result in zip(issue_dates, results, strict=True):
            if isinstance(result, str):
                skipped += 1
                if result:
                    print(f"WASDE {issued_on}\n{result}")
                continue
            url, rows = result
            if issued_on in parsed:
                if set(rows) != parsed[issued_on]:
                    raise ValueError(f"Conflicting WASDE reports on {issued_on}")
                continue
            parsed[issued_on] = set(rows)
            vintages.extend(
                Vintage(
                    row.series_id,
                    row.crop_year,
                    issued_on.isoformat(),
                    row.status,
                    row.ending_stocks_mmt,
                    row.domestic_use_mmt,
                    url,
                    loaded_at,
                )
                for row in rows
            )

    if not vintages:
        raise ValueError("No WASDE releases with both global balance sheets")
    store_wasde(vintages, db_path)
    return len(parsed), len(vintages), skipped


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw-dir", type=Path, default=RAW_DATA_DIR / "wasde")
    parser.add_argument("--db", type=Path, default=DB_PATH)
    parser.add_argument(
        "--refresh-index", action="store_true", help="Refresh the archive catalogue."
    )
    args = parser.parse_args()
    count, vintages, skipped = collect_wasde(
        args.raw_dir, args.db, refresh_index=args.refresh_index
    )
    print(
        f"WASDE: {count} дат выпуска, {vintages} значений по сезонам. Пропущено записей каталога: {skipped}."
    )


if __name__ == "__main__":
    main()
