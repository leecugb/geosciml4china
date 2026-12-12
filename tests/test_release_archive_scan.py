"""Release archive privacy and required-content checks."""
from pathlib import Path
import importlib.util
import zipfile

import pytest


def _module():
    path = Path(__file__).resolve().parents[1] / "tools" / "prepare_release.py"
    spec = importlib.util.spec_from_file_location("prepare_release_test", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("text", [
    r"D:\\新疆115\\K45C001004新疆吉木萨尔县",
    "D:/新疆115/K45C001004",
    r"C:\\Users\\Administrator\\project",
    "C:/Users/ADMINI~1/.claude/projects",
    r"E:\\JWD_session_20261124_self_support\\workspace",
])
def test_private_path_patterns_cover_native_and_session_locations(text):
    module = _module()
    assert module.PRIVATE_PATTERN.search(text)


def test_environment_python_path_is_not_private_data():
    module = _module()
    assert not module.PRIVATE_PATTERN.search(r"C:\ProgramData\anaconda3\python.exe")


def test_yaml_private_path_is_detected_inside_wheel(tmp_path):
    module = _module()
    wheel = tmp_path / "sample.whl"
    with zipfile.ZipFile(wheel, "w") as archive:
        archive.writestr("public-ci.yml", "root: D:/新疆115/K45C001004\n")
    report = module.inspect_archive(wheel)
    assert report["private_path_members"] == ["public-ci.yml"]
    assert report["pass"] is False


def test_required_release_modules_cover_unified_inheritance_and_age_parser():
    module = _module()
    required = set(module.REQUIRED_MEMBERS)
    assert "geosciml4china/calibrate/codebook.py" in required
    assert "geosciml4china/temporal.py" in required
    assert "geosciml4china/convert/lite/views.py" in required
    assert "docs/codebook_inheritance.md" in required
    assert "docs/geologic_unit_age_resolution.md" in required


def test_publication_content_is_rejected_from_release(tmp_path):
    module = _module()
    wheel = tmp_path / "publication.whl"
    with zipfile.ZipFile(wheel, "w") as archive:
        archive.writestr("paper.txt", "Earth Science Informatics manuscript\n")
    report = module.inspect_archive(wheel)
    assert report["publication_members"] == ["paper.txt"]
    assert report["pass"] is False
