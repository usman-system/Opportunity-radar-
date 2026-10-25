from src.seed_data import get_seed_records

def test_seed_records_count():
    records = get_seed_records()
    assert len(records) == 5

def test_all_seed_records_start_in_pending_review():
    records = get_seed_records()
    for opp in records:
        assert opp.review_status == "pending_review"

def test_unverified_records_do_not_claim_verified_eligibility():
    records = get_seed_records()
    for opp in records:
        assert opp.eligibility_status == "unconfirmed"
        assert opp.eligibility_evidence is None

def test_nasa_space_apps_audit_dates():
    records = {opp.canonical_url: opp for opp in get_seed_records()}
    nasa = records["https://www.spaceappschallenge.org/2026/"]
    assert nasa.deadline == "2026-11-15"
    assert nasa.lifecycle_status == "open"

def test_urc_registration_deadline():
    records = {opp.canonical_url: opp for opp in get_seed_records()}
    urc = records["https://urc.marssociety.org/home/about-urc"]
    assert urc.deadline == "2026-10-30"
    assert urc.lifecycle_status == "open"

def test_erc_historical_edition_is_marked_closed():
    records = {opp.canonical_url: opp for opp in get_seed_records()}
    erc = records["https://roverchallenge.eu/en/main-page/"]
    assert erc.deadline == "2026-03-15"
    assert erc.lifecycle_status == "closed"

def test_unverified_calls_have_no_assumed_deadlines():
    records = {opp.canonical_url: opp for opp in get_seed_records()}
    esa = records["https://www.esa.int/Education/Fly_Your_Satellite/"]
    ansys = records["https://www.ansys.com/academic/students"]
    assert esa.deadline is None
    assert esa.lifecycle_status == "unknown"
    assert ansys.deadline is None
    assert ansys.lifecycle_status == "unknown"
