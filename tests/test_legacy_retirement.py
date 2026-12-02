import re

import config_reader

PROJECT_DIR = config_reader.project_dir()

# Packages that existed only for app.py (Streamlit + its dataframe
# library), or became orphaned transitives once those two are gone
# (RF-37, decision 27 of the plan).
RETIRED_PACKAGES = (
    "streamlit",
    "pandas",
    "altair",
    "pyarrow",
    "pydeck",
    "numpy",
    "pillow",
    "gitpython",
    "gitdb",
    "jsonschema",
    "narwhals",
    "tornado",
    "watchdog",
    "toml",
    "tenacity",
    "blinker",
    "cachetools",
)


def _project_python_files():
    """The root-level scripts and the test suite -- this project has no
    package directory (AGENTS.md): every .py file that matters lives in
    one of these two places."""
    files = list(PROJECT_DIR.glob("*.py"))
    files += list((PROJECT_DIR / "tests").glob("*.py"))
    return files


def test_app_py_no_longer_exists():
    assert not (PROJECT_DIR / "app.py").exists()


def test_no_project_module_imports_streamlit_or_pandas():
    pattern = re.compile(r"^\s*(import|from)\s+(streamlit|pandas|altair)\b", re.MULTILINE)
    for path in _project_python_files():
        text = path.read_text()
        match = pattern.search(text)
        assert match is None, f"{path} still references {match and match.group(0)!r}"


def test_requirements_txt_has_no_retired_package():
    text = (PROJECT_DIR / "requirements.txt").read_text().lower()
    for package in RETIRED_PACKAGES:
        assert package not in text, f"'{package}' is still listed in requirements.txt"


def test_requirements_txt_keeps_jinja2_as_a_direct_dependency():
    text = (PROJECT_DIR / "requirements.txt").read_text()
    assert re.search(r"^Jinja2==", text, re.IGNORECASE | re.MULTILINE)


def test_requirements_txt_keeps_the_web_process_dependencies():
    text = (PROJECT_DIR / "requirements.txt").read_text()
    for package in ("fastapi", "uvicorn", "requests", "PyYAML", "python-dotenv"):
        assert re.search(rf"^{re.escape(package)}==", text, re.IGNORECASE | re.MULTILINE)
