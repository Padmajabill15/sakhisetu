"""Tests for public-resource acquisition; all files live in temporary folders."""

import hashlib
import json
import tempfile
import unittest
from email.message import Message
from io import BytesIO
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

from src.acquire_data import (
    AccessApprovalRequired,
    AcquisitionError,
    PublicResource,
    download_factsheet,
    download_public_resource,
)


class FakeResponse(BytesIO):
    def __init__(self, body: bytes, content_type: str = "application/pdf") -> None:
        super().__init__(body)
        self.status = 200
        self.headers = Message()
        self.headers["Content-Type"] = content_type
        self.headers["Content-Length"] = str(len(body))

    def getcode(self) -> int:
        return self.status

    def geturl(self) -> str:
        return "https://dhsprogram.com/public/test.pdf"


class AcquireDataTests(unittest.TestCase):
    def test_dry_run_creates_no_files_or_network_requests(self):
        with tempfile.TemporaryDirectory() as directory:
            resource = PublicResource(
                "test pdf", "https://dhsprogram.com/public/test.pdf", "data/raw/docs/test.pdf", 1, 1000
            )
            with patch("src.acquire_data.urllib.request.urlopen") as urlopen:
                result = download_public_resource(resource, project_root=Path(directory), dry_run=True)
            self.assertTrue(result["dry_run"])
            self.assertFalse(Path(directory, "data").exists())
            urlopen.assert_not_called()

    def test_download_installs_verified_pdf_and_provenance(self):
        body = b"%PDF-1.4\nsmall temporary test document\n%%EOF"
        resource = PublicResource(
            "test pdf", "https://dhsprogram.com/public/test.pdf", "data/raw/docs/test.pdf", 10, 1000
        )
        with tempfile.TemporaryDirectory() as directory:
            with patch("src.acquire_data.urllib.request.urlopen", return_value=FakeResponse(body)):
                result = download_public_resource(resource, project_root=Path(directory))
            output = Path(directory, "data/raw/docs/test.pdf")
            provenance = output.with_suffix(".pdf.provenance.json")
            self.assertEqual(output.read_bytes(), body)
            self.assertEqual(result["sha256"], hashlib.sha256(body).hexdigest())
            self.assertEqual(
                json.loads(provenance.read_text(encoding="utf-8"))["file_size_bytes"], len(body)
            )

    def test_rejects_non_official_url_before_request(self):
        resource = PublicResource(
            "untrusted", "https://example.org/test.pdf", "data/raw/docs/test.pdf", 1, 1000
        )
        with tempfile.TemporaryDirectory() as directory:
            with patch("src.acquire_data.urllib.request.urlopen") as urlopen:
                with self.assertRaises(AcquisitionError):
                    download_public_resource(resource, project_root=Path(directory))
            urlopen.assert_not_called()

    def test_reports_approval_required_on_http_403(self):
        resource = PublicResource(
            "restricted test", "https://dhsprogram.com/private/test.pdf", "data/raw/docs/test.pdf", 1, 1000
        )
        error = HTTPError(resource.url, 403, "Forbidden", {}, None)
        with tempfile.TemporaryDirectory() as directory:
            with patch("src.acquire_data.urllib.request.urlopen", side_effect=error):
                with self.assertRaises(AccessApprovalRequired):
                    download_public_resource(resource, project_root=Path(directory))
            self.assertEqual(list(Path(directory).rglob("*.*")), [])

    def test_rejects_html_response_without_installing_it(self):
        resource = PublicResource(
            "test pdf", "https://dhsprogram.com/public/test.pdf", "data/raw/docs/test.pdf", 1, 1000
        )
        with tempfile.TemporaryDirectory() as directory:
            with patch(
                "src.acquire_data.urllib.request.urlopen",
                return_value=FakeResponse(b"<html>login</html>", "text/html"),
            ):
                with self.assertRaises(AccessApprovalRequired):
                    download_public_resource(resource, project_root=Path(directory))
            self.assertFalse(Path(directory, "data/raw/docs/test.pdf").exists())

    def test_refuses_to_overwrite_existing_file(self):
        resource = PublicResource(
            "test pdf", "https://dhsprogram.com/public/test.pdf", "data/raw/docs/test.pdf", 1, 1000
        )
        with tempfile.TemporaryDirectory() as directory:
            existing = Path(directory, "data/raw/docs/test.pdf")
            existing.parent.mkdir(parents=True)
            existing.write_bytes(b"user file")
            with patch("src.acquire_data.urllib.request.urlopen") as urlopen:
                with self.assertRaisesRegex(AcquisitionError, "Refusing to overwrite"):
                    download_public_resource(resource, project_root=Path(directory))
            self.assertEqual(existing.read_bytes(), b"user file")
            urlopen.assert_not_called()

    def test_factsheet_download_is_limited_to_official_host_and_expected_directory(self):
        with tempfile.TemporaryDirectory() as directory:
            result = download_factsheet(
                "https://www.nfhsiips.in/nfhsuser/factsheet.pdf",
                "district.pdf",
                project_root=Path(directory),
                dry_run=True,
            )
            self.assertTrue(result["destination"].endswith("data\\raw\\factsheets\\district.pdf"))
            with self.assertRaises(AcquisitionError):
                download_factsheet(
                    "https://dhsprogram.com/pubs/factsheet.pdf",
                    "district.pdf",
                    project_root=Path(directory),
                    dry_run=True,
                )


if __name__ == "__main__":
    unittest.main()