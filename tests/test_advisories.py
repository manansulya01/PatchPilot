import json

from findings.advisories import query_osv_for_resolved_dependencies


class _FakeResp:
    def __init__(self, payload):
        self._payload = json.dumps(payload).encode("utf-8")

    def read(self, _n=None):
        return self._payload

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


def test_osv_query_returns_vulnerable_advisories(monkeypatch):
    def fake_urlopen(req, timeout=10):
        body = json.loads(req.data.decode("utf-8"))
        assert body["package"]["name"] == "requests"
        return _FakeResp({"vulns": [{"id": "GHSA-test", "summary": "test vuln", "affected": [{"ranges": [{"type": "ECOSYSTEM", "events": [{"introduced": "0"}, {"fixed": "2.32.0"}]}]}]}]})

    monkeypatch.setattr("findings.advisories.urlopen", fake_urlopen)
    report = query_osv_for_resolved_dependencies([
        {"ecosystem": "python", "name": "requests", "resolved_version": "2.31.0"}
    ])
    assert report["queried"] == 1
    assert report["errors"] == []
    assert report["advisories"][0]["advisory_id"] == "GHSA-test"
    assert report["advisories"][0]["status"] == "VULNERABLE"


def test_osv_query_failure_is_reported_not_raised(monkeypatch):
    def fake_urlopen(req, timeout=10):
        raise TimeoutError("timeout")

    monkeypatch.setattr("findings.advisories.urlopen", fake_urlopen)
    report = query_osv_for_resolved_dependencies([
        {"ecosystem": "npm", "name": "lodash", "resolved_version": "4.17.20"}
    ])
    assert report["queried"] == 1
    assert report["advisories"] == []
    assert report["errors"][0]["error"] == "TimeoutError"