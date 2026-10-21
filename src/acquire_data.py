"""Acquire approved public SakhiSetu source documents safely.

Restricted survey microdata is intentionally not downloaded by this module.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import tempfile
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

from src import config

DHS_SURVEY_PAGE = "https://dhsprogram.com/data/dataset/India_Standard-DHS_2020.cfm?flag=0"
DHS_ACCESS_INSTRUCTIONS = "https://dhsprogram.com/data/Access-Instructions.cfm"
NFHS_HOME_PAGE = "https://www.nfhsiips.in/nfhsuser/index.php"


class AcquisitionError(RuntimeError):
    """A public resource could not be safely acquired or verified."""


class AccessApprovalRequired(AcquisitionError):
    """The requested resource requires registration or access approval."""


@dataclass(frozen=True)
class PublicResource:
    name: str
    url: str
    relative_path: str
    minimum_size_bytes: int
    maximum_size_bytes: int
    expected_content_type: str = "application/pdf"


FR375_REPORT = PublicResource(
    name="NFHS-5 India report FR375",
    url="https://dhsprogram.com/pubs/pdf/FR375/FR375.pdf",
    relative_path="data/raw/docs/FR375.pdf",
    minimum_size_bytes=100_000,
    maximum_size_bytes=30_000_000,
)

OFFICIAL_FACTSHEET_HOSTS = frozenset({"nfhsiips.in", "www.nfhsiips.in"})
OFFICIAL_DHS_HOSTS = frozenset({"dhsprogram.com", "www.dhsprogram.com"})


def _is_official_host(host: str | None) -> bool:
    if host is None:
        return False
    normalized = host.lower().rstrip(".")
    return any(
        normalized == domain or normalized.endswith(f".{domain}")
        for domain in OFFICIAL_DHS_HOSTS | OFFICIAL_FACTSHEET_HOSTS
    )


def _validate_official_url(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme != "https" or not _is_official_host(parsed.hostname):
        raise AcquisitionError(
            "Only HTTPS URLs on the verified DHS Program or NFHS/IIPS official "
            "domains are allowed. Do not use private mirrors or authenticated URLs."
        )
    if parsed.username or parsed.password:
        raise AcquisitionError("URLs must not contain embedded credentials.")


def _destination_for(resource: PublicResource, project_root: Path) -> Path:
    relative_path = Path(resource.relative_path)
    if relative_path.is_absolute():
        raise AcquisitionError("Resource destination must be project-relative.")
    root = project_root.resolve()
    destination = (root / relative_path).resolve()
    if not destination.is_relative_to(root):
        raise AcquisitionError("Resource destination must remain inside the project.")
    return destination


def _write_json_atomically(destination: Path, data: dict[str, object]) -> None:
    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=destination.parent,
            prefix=f".{destination.name}.",
            suffix=".tmp",
            delete=False,
        ) as temporary_file:
            temporary_path = Path(temporary_file.name)
            json.dump(data, temporary_file, indent=2, sort_keys=True)
            temporary_file.write("\n")
            temporary_file.flush()
            os.fsync(temporary_file.fileno())
        os.replace(temporary_path, destination)
    finally:
        if temporary_path is not None and temporary_path.exists():
            temporary_path.unlink()


def download_public_resource(
    resource: PublicResource,
    *,
    project_root: Path = config.PROJECT_ROOT,
    dry_run: bool = False,
    timeout_seconds: int = 30,
    chunk_size: int = 1024 * 1024,
) -> dict[str, object]:
    """Download one public official PDF, verify it, and atomically install it."""
    _validate_official_url(resource.url)
    destination = _destination_for(resource, project_root)
    provenance_path = destination.with_suffix(destination.suffix + ".provenance.json")
    if dry_run:
        return {
            "dry_run": True,
            "name": resource.name,
            "source_url": resource.url,
            "destination": str(destination),
            "message": "No network request made and no files created.",
        }

    if destination.exists() or provenance_path.exists():
        raise AcquisitionError(
            f"Refusing to overwrite an existing file or provenance record: {destination}"
        )

    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary_path: Path | None = None
    request = urllib.request.Request(
        resource.url,
        headers={"User-Agent": "SakhiSetu-research-project/0.1 (public document fetch)"},
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout_seconds) as response:
            status = getattr(response, "status", response.getcode())
            if status != 200:
                if status in {401, 403}:
                    raise AccessApprovalRequired(
                        f"Access to {resource.name} requires registration or approval "
                        f"(HTTP {status}); no credentials were supplied or requested."
                    )
                raise AcquisitionError(f"Download failed with HTTP status {status}.")

            final_url = response.geturl()
            _validate_official_url(final_url)
            content_type = response.headers.get_content_type().lower()
            if content_type != resource.expected_content_type.lower():
                if content_type in {"text/html", "application/xhtml+xml"}:
                    raise AccessApprovalRequired(
                        "The server returned an HTML page instead of the requested "
                        "document. This can indicate a sign-in or approval page; "
                        "the response was discarded."
                    )
                raise AcquisitionError(
                    f"Unexpected content type {content_type!r}; expected "
                    f"{resource.expected_content_type!r}."
                )

            content_length = response.headers.get("Content-Length")
            if content_length and int(content_length) > resource.maximum_size_bytes:
                raise AcquisitionError(
                    f"Server-reported size {content_length} exceeds the configured limit."
                )

            digest = hashlib.sha256()
            total_bytes = 0
            with tempfile.NamedTemporaryFile(
                mode="wb",
                dir=destination.parent,
                prefix=f".{destination.name}.",
                suffix=".download",
                delete=False,
            ) as temporary_file:
                temporary_path = Path(temporary_file.name)
                while chunk := response.read(chunk_size):
                    total_bytes += len(chunk)
                    if total_bytes > resource.maximum_size_bytes:
                        raise AcquisitionError("Download exceeded the configured size limit.")
                    digest.update(chunk)
                    temporary_file.write(chunk)
                temporary_file.flush()
                os.fsync(temporary_file.fileno())

        if total_bytes < resource.minimum_size_bytes:
            raise AcquisitionError(
                f"Downloaded file is suspiciously small ({total_bytes} bytes; "
                f"minimum {resource.minimum_size_bytes})."
            )

        with temporary_path.open("rb") as downloaded_file:
            if resource.expected_content_type == "application/pdf":
                if not downloaded_file.read(5).startswith(b"%PDF-"):
                    raise AcquisitionError("Downloaded content does not have a PDF signature.")

        sha256 = digest.hexdigest()
        os.replace(temporary_path, destination)
        temporary_path = None
        record: dict[str, object] = {
            "name": resource.name,
            "source_url": resource.url,
            "final_url": final_url,
            "downloaded_at_utc": datetime.now(timezone.utc).isoformat(),
            "file_path": str(destination.relative_to(Path(project_root).resolve())),
            "file_size_bytes": total_bytes,
            "sha256": sha256,
            "content_type": content_type,
            "integrity_checks": ["HTTP 200", "official HTTPS host", "content type", "PDF signature", "size limits"],
        }
        _write_json_atomically(provenance_path, record)
        print(f"Downloaded {resource.name}: {total_bytes:,} bytes; SHA-256 {sha256}")
        print(f"Saved to {destination}")
        print(f"Provenance: {provenance_path}")
        return record
    except urllib.error.HTTPError as error:
        if error.code in {401, 403}:
            raise AccessApprovalRequired(
                f"Access to {resource.name} requires registration or approval "
                f"(HTTP {error.code}); no credentials were supplied or requested."
            ) from error
        raise AcquisitionError(f"HTTP {error.code} while downloading {resource.name}.") from error
    except urllib.error.URLError as error:
        raise AcquisitionError(f"Network error downloading {resource.name}: {error.reason}") from error
    finally:
        if temporary_path is not None and temporary_path.exists():
            temporary_path.unlink()


def download_factsheet(
    url: str,
    filename: str,
    *,
    project_root: Path = config.PROJECT_ROOT,
    dry_run: bool = False,
) -> dict[str, object]:
    """Download an explicitly selected public NFHS/IIPS factsheet PDF."""
    _validate_official_url(url)
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower().rstrip(".")
    if not any(host == domain or host.endswith(f".{domain}") for domain in OFFICIAL_FACTSHEET_HOSTS):
        raise AcquisitionError("Factsheets must come from the official NFHS/IIPS website.")
    safe_name = Path(filename)
    if safe_name.name != filename or safe_name.suffix.lower() != ".pdf":
        raise AcquisitionError("Factsheet filename must be a simple .pdf filename, without directories.")
    resource = PublicResource(
        name=f"NFHS district factsheet: {filename}",
        url=url,
        relative_path=(Path("data") / "raw" / "factsheets" / safe_name).as_posix(),
        minimum_size_bytes=10_000,
        maximum_size_bytes=30_000_000,
    )
    return download_public_resource(resource, project_root=project_root, dry_run=dry_run)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true", help="Show the FR375 destination without a network request.")
    mode.add_argument("--download-fr375", action="store_true", help="Download the public official FR375 report.")
    arguments = parser.parse_args()
    try:
        result = download_public_resource(FR375_REPORT, dry_run=arguments.dry_run)
        if arguments.dry_run:
            print(json.dumps(result, indent=2))
        return 0
    except AccessApprovalRequired as error:
        print(f"STOP: {error}")
        print(f"Official access instructions: {DHS_ACCESS_INSTRUCTIONS}")
        return 2
    except AcquisitionError as error:
        print(f"ERROR: {error}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())