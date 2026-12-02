from dependency_updates import _registry_latest, _stable_pypi_version, check_dependency_updates


def test_registry_comparison_marks_updates_and_current_versions():
    dependencies = [
        {"ecosystem": "python", "name": "FastAPI", "resolved_version": "0.100.0"},
        {"ecosystem": "npm", "name": "react", "resolved_version": "19.0.0"},
    ]

    def lookup(ecosystem, name):
        return ("0.115.6", "pypi.org") if ecosystem == "python" else ("18.3.0", "registry.npmjs.org")

    report = check_dependency_updates(dependencies, lookup=lookup)

    assert report["checked"] == 2
    assert report["updates_available"] == 1
    assert report["current"] == 1
    assert report["unknown"] == 0
    assert {item["name"]: item["status"] for item in report["results"]} == {
        "FastAPI": "UPDATE_AVAILABLE",
        "react": "CURRENT",
    }


def test_registry_lookup_failure_is_unknown_not_current():
    def lookup(_ecosystem, _name):
        raise TimeoutError("registry timed out")

    report = check_dependency_updates([
        {"ecosystem": "npm", "name": "left-pad", "resolved_version": "1.3.0"},
    ], lookup=lookup)

    assert report["unknown"] == 1
    assert report["updates_available"] == 0
    assert report["results"][0]["status"] == "UNKNOWN"
    assert "TimeoutError" in report["results"][0]["note"]


def test_registry_checks_deduplicate_and_respect_limit():
    dependencies = [
        {"ecosystem": "npm", "name": "react", "resolved_version": "18.0.0"},
        {"ecosystem": "npm", "name": "react", "resolved_version": "18.0.0"},
        {"ecosystem": "npm", "name": "vite", "resolved_version": "6.0.0"},
    ]
    calls = []

    def lookup(ecosystem, name):
        calls.append((ecosystem, name))
        return "99.0.0", "registry.npmjs.org"

    report = check_dependency_updates(dependencies, max_checks=1, lookup=lookup)

    assert report["checked"] == 1
    assert report["skipped"] == 1
    assert len(calls) == 1


def test_invalid_versions_are_unknown_not_guessed():
    report = check_dependency_updates([
        {"ecosystem": "npm", "name": "legacy", "resolved_version": "not-a-version"},
    ], lookup=lambda *_: ("2.0.0", "registry.npmjs.org"))

    assert report["results"][0]["status"] == "UNKNOWN"


def test_pypi_latest_stable_ignores_prereleases_and_yanked_files():
    metadata = {
        "info": {"version": "3.0.0rc1"},
        "releases": {
            "2.8.0": [{"yanked": False}],
            "2.9.0": [{"yanked": True}],
            "3.0.0rc1": [{"yanked": False}],
            "3.0.0.dev1": [{"yanked": False}],
        },
    }

    assert _stable_pypi_version(metadata) == "2.8.0"


def test_registry_check_limit_is_validated():
    import pytest

    with pytest.raises(ValueError, match="between 1 and 200"):
        check_dependency_updates([], max_checks=0)



def test_npm_registry_ignores_prerelease_latest_tag(monkeypatch):
    import dependency_updates

    monkeypatch.setattr(dependency_updates, "_fetch_json", lambda _url: {
        "dist-tags": {"latest": "4.0.0-beta.1"},
        "versions": {
            "3.8.0": {},
            "4.0.0-beta.1": {},
            "4.0.0-rc.2": {},
        },
    })

    assert _registry_latest("npm", "sample") == ("3.8.0", "registry.npmjs.org")


def test_pypi_registry_ignores_empty_and_yanked_releases():
    metadata = {
        "info": {"version": "5.0.0"},
        "releases": {
            "4.0.0": [],
            "4.1.0": [{"yanked": True}],
            "4.2.0": [{"yanked": False}],
        },
    }

    assert _stable_pypi_version(metadata) == "4.2.0"



def test_pypi_does_not_fall_back_when_all_stable_releases_are_unavailable():
    metadata = {
        "info": {"version": "5.0.0"},
        "releases": {"5.0.0": [{"yanked": True}]},
    }

    assert _stable_pypi_version(metadata) is None
