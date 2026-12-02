import hashlib
import re

import config_reader

VENDOR_DIR = config_reader.project_dir() / "static" / "vendor"


def test_echarts_vendor_file_exists():
    assert (VENDOR_DIR / "echarts.min.js").is_file()


def test_echarts_sha256_matches_vendor_md():
    recorded = re.search(
        r"SHA-256:\s*`([a-f0-9]{64})`", (VENDOR_DIR / "VENDOR.md").read_text()
    ).group(1)

    actual = hashlib.sha256((VENDOR_DIR / "echarts.min.js").read_bytes()).hexdigest()

    assert actual == recorded
