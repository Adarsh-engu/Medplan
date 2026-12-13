from pathlib import Path


def test_all_test_fixtures_are_local() -> None:
    test_directory = Path(__file__).parent
    legacy_directory = "".join(("sam", "ples"))

    for test_file in test_directory.glob("test_*.py"):
        assert legacy_directory not in test_file.read_text(encoding="utf-8"), test_file
