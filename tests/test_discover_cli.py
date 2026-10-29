import os
import sqlite3
from datetime import date, timedelta
import pytest
from src.store import init_db
from src.review_cli import main as cli_review_main
from scripts.discover import main as cli_discover_main

FUTURE_DEADLINE = (date.today() + timedelta(days=30)).isoformat()

@pytest.fixture
def isolated_db(tmp_path):
    db_file = str(tmp_path / "cli_test.db")
    conn = init_db(db_file)
    conn.close()
    return db_file

@pytest.fixture
def mock_fetch(monkeypatch):
    nasa_payload = f'''{{
      "events": [
        {{
          "title": "Mock NASA Challenge 2026",
          "url": "https://www.spaceappschallenge.org/mock-2026",
          "summary": "Mock summary",
          "event_dates": {{"submission_deadline": "{FUTURE_DEADLINE}"}}
        }}
      ]
    }}'''
    urc_payload = f'''<!DOCTYPE html><html><body>
      <div class="competition-announcement">
        <h2><a href="/rules-2026">Mock URC 2026</a></h2>
        <p class="summary">Mock rover contest</p>
        <div class="dates">Registration Deadline: {FUTURE_DEADLINE}</div>
      </div>
    </body></html>'''

    def fake_fetch(url, timeout):
        if "spaceappschallenge" in url:
            return nasa_payload
        if "urc.marssociety.org" in url:
            return urc_payload
        raise Exception(f"Unknown URL {url}")

    monkeypatch.setattr("scripts.discover.fetch_source_payload", fake_fetch)

def test_list_sources_requires_no_db(capsys, tmp_path):
    non_existent_db = str(tmp_path / "never_created.db")
    exit_code = cli_discover_main(["--list-sources", "--db", non_existent_db])
    assert exit_code == 0
    assert not os.path.exists(non_existent_db)
    captured = capsys.readouterr().out
    assert "nasa_space_apps" in captured
    assert "university_rover_challenge" in captured

def test_unknown_source_returns_exit_code_2(isolated_db, capsys):
    code = cli_discover_main(["--db", isolated_db, "--source", "non_existent_source"])
    assert code == 2
    err = capsys.readouterr().err
    assert "Unknown source 'non_existent_source'" in err

def test_invalid_arguments_returns_exit_code_2(isolated_db):
    assert cli_discover_main(["--db", isolated_db, "--timeout", "-5"]) == 2
    assert cli_discover_main(["--db", isolated_db, "--max-candidates", "0"]) == 2

def test_dry_run_creates_no_database_and_writes_nothing(tmp_path, mock_fetch):
    non_existent_db = str(tmp_path / "dry_run.db")
    code = cli_discover_main(["--db", non_existent_db, "--dry-run"])
    assert code == 0
    assert not os.path.exists(non_existent_db)

def test_dry_run_identifies_duplicates_when_db_exists(isolated_db, mock_fetch):
    assert cli_discover_main(["--db", isolated_db, "--source", "nasa_space_apps"]) == 0
    assert cli_discover_main(["--db", isolated_db, "--source", "nasa_space_apps", "--dry-run"]) == 0

def test_dry_run_preserves_existing_database_unmodified(isolated_db, mock_fetch):
    assert cli_discover_main(["--db", isolated_db, "--source", "nasa_space_apps"]) == 0
    conn = sqlite3.connect(isolated_db)
    cur = conn.cursor()
    cur.execute("SELECT count(*), max(discovered_at) FROM opportunities")
    before_state = cur.fetchone()
    conn.close()

    assert cli_discover_main(["--db", isolated_db, "--source", "university_rover_challenge", "--dry-run"]) == 0

    conn = sqlite3.connect(isolated_db)
    cur = conn.cursor()
    cur.execute("SELECT count(*), max(discovered_at) FROM opportunities")
    after_state = cur.fetchone()
    conn.close()

    assert before_state == after_state

def test_max_candidates_cap(isolated_db, mock_fetch, capsys):
    code = cli_discover_main(["--db", isolated_db, "--max-candidates", "1"])
    assert code == 0
    out = capsys.readouterr().out
    assert "Candidates processed: 1 (capped)" in out

def test_source_failure_isolation_and_exit_code_3(isolated_db, monkeypatch, capsys):
    def failing_fetch(url, timeout):
        if "spaceappschallenge" in url:
            from src.discovery import DiscoveryError
            raise DiscoveryError("NASA network timed out")
        return '<!DOCTYPE html><html><body></body></html>'

    monkeypatch.setattr("scripts.discover.fetch_source_payload", failing_fetch)
    code = cli_discover_main(["--db", isolated_db])
    assert code == 3
    out = capsys.readouterr().out
    assert "Sources failed: 1" in out
    assert "Sources succeeded: 1" in out

def test_rediscovery_preserves_review_status_via_cli(isolated_db, mock_fetch, monkeypatch):
    assert cli_discover_main(["--db", isolated_db, "--source", "nasa_space_apps"]) == 0

    conn = sqlite3.connect(isolated_db)
    cur = conn.cursor()
    cur.execute("SELECT id FROM opportunities WHERE canonical_url = 'https://www.spaceappschallenge.org/mock-2026'")
    rec_id = cur.fetchone()[0]
    conn.close()

    monkeypatch.setattr("builtins.input", lambda prompt="": "APPROVE")
    assert cli_review_main(["--db", isolated_db, "approve", rec_id]) == 0

    assert cli_discover_main(["--db", isolated_db, "--source", "nasa_space_apps"]) == 0

    conn = sqlite3.connect(isolated_db)
    cur = conn.cursor()
    cur.execute("SELECT review_status FROM opportunities WHERE id = ?", (rec_id,))
    assert cur.fetchone()[0] == "approved"
    conn.close()

def test_fetch_failure(isolated_db, monkeypatch, capsys):
    def failing_fetch(url, timeout):
        raise Exception('Simulated network failure')
    monkeypatch.setattr('scripts.discover.fetch_source_payload', failing_fetch)

    code = cli_discover_main(['--db', isolated_db, '--source', 'nasa_space_apps'])
    assert code == 3
    captured = capsys.readouterr()
    assert 'FETCH_FAILED' in captured.err
    assert 'Fetch failures: 1' in captured.out

def test_parse_failure(isolated_db, monkeypatch, capsys):
    def working_fetch(url, timeout):
        return '<html></html>'
    monkeypatch.setattr('scripts.discover.fetch_source_payload', working_fetch)

    def failing_adapter(*args, **kwargs):
        raise Exception('Simulated parse failure')
    monkeypatch.setattr('scripts.discover.ADAPTER_MAP', {'nasa_space_apps': failing_adapter})

    code = cli_discover_main(['--db', isolated_db, '--source', 'nasa_space_apps'])
    assert code == 3
    captured = capsys.readouterr()
    assert 'PARSE_FAILED' in captured.err
    assert 'Parse failures: 1' in captured.out

def test_zero_candidates(isolated_db, monkeypatch, capsys):
    def working_fetch(url, timeout):
        return '<html></html>'
    monkeypatch.setattr('scripts.discover.fetch_source_payload', working_fetch)

    code = cli_discover_main(['--db', isolated_db, '--source', 'university_rover_challenge'])
    assert code == 0
    captured = capsys.readouterr()
    assert 'ZERO_CANDIDATES' in captured.err
    assert 'Zero-candidate sources: 1' in captured.out

def test_candidates_found(isolated_db, monkeypatch, capsys):
    def working_fetch(url, timeout):
        return '<html></html>'
    monkeypatch.setattr('scripts.discover.fetch_source_payload', working_fetch)

    from src.discovery import RawCandidate
    def working_adapter(*args, **kwargs):
        return [RawCandidate(source_id='nasa_space_apps', title='Mock', raw_content='Mock', source_url='https://example.com', canonical_url='https://example.com', discovered_at='2026-10-28T12:00:00Z', deadline=None, lifecycle_status='open', eligibility_evidence=None, evidence_url=None)]
    monkeypatch.setattr('scripts.discover.ADAPTER_MAP', {'nasa_space_apps': working_adapter})

    code = cli_discover_main(['--db', isolated_db, '--source', 'nasa_space_apps', '--dry-run'])
    assert code == 0
    captured = capsys.readouterr()
    assert 'CANDIDATES_FOUND (1)' in captured.out
    assert 'Sources with candidates: 1' in captured.out
