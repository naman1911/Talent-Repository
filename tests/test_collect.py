import json

from talent_repo import bio, collect

TEAM_PAGE = """
<html><body>
<button aria-controls="e-n-tab-content-1">Chennai</button>
<button aria-controls="e-n-tab-content-2">Mumbai</button>
<div id="e-n-tab-content-1">
  <div class="card">
    <div class="team-text-parent-container"></div>
    <div class="elementor-widget-text-editor">Damanjeet has 26 years of seagoing experience on bulk carriers and is
      currently Synergy’s Marine Manager and Designated Person Ashore. He joined the company in 2013.
      He loves travelling, sports and films.</div>
    <p class="elementor-heading-title">Capt. Damanjeet Singh Bakshi</p>
  </div>
</div>
<div id="e-n-tab-content-2">
  <div class="card">
    <div class="team-text-parent-container"></div>
    <div class="elementor-widget-text-editor">Shireesh is Fleet Manager for Crewing Operations at Synergy.</div>
    <p class="elementor-heading-title">Capt. Shireesh Lall</p>
  </div>
  <div class="card">
    <div class="team-text-parent-container"></div>
    <div class="elementor-widget-text-editor">Shireesh is Fleet Manager for Crewing Operations at Synergy.</div>
    <div class="elementor-widget-text-editor">Kiran joined Synergy Marine Group in 2022 and serves as Senior Manager
      – HR Business Partner. With over 15 years of HR experience, she works with leadership teams.</div>
    <p class="elementor-heading-title">Kiran Arora</p>
  </div>
</div>
</body></html>
"""
URL = "https://www.synergymarinegroup.com/about/meet-the-team/india/"


def test_synergy_extractor_assigns_city_and_own_bio():
    cards = collect.synergy_team(TEAM_PAGE, URL)
    assert [(c.name, c.office_city) for c in cards] == [
        ("Capt. Damanjeet Singh Bakshi", "Chennai"), ("Capt. Shireesh Lall", "Mumbai"), ("Kiran Arora", "Mumbai")]
    # The leftover copy of a neighbour's bio in the page template is not used.
    assert cards[2].bio.startswith("Kiran joined")
    assert cards[1].bio.startswith("Shireesh is Fleet Manager")


def test_card_to_record_reads_only_what_the_bio_states():
    card = collect.synergy_team(TEAM_PAGE, URL)[0]
    record = collect.card_to_record(card, "Synergy Marine Group", today="2026-12-14")
    assert record["current_title"] == "Marine Manager"            # shortest title the prose supports
    assert record["sea_experience_years"] == 26 and record["total_experience_years"] is None
    assert record["vessel_types"] == ["Bulk Carrier"]
    assert record["sea_rank"] == "Master"
    assert record["career_history"][0]["start_year"] == 2013
    assert record["india_connection"]["status"] == "confirmed"
    assert "travelling" not in record["profile_summary"]      # private-life sentence is dropped
    assert record["sources"] == [{"url": URL, "type": "company_website", "accessed": "2026-12-14"}]


def test_overrides_can_set_fields_and_skip():
    card = collect.synergy_team(TEAM_PAGE, URL)[2]
    record = collect.card_to_record(card, "X", {"X|Kiran Arora": {"current_title": "HR Business Partner", "department": "HR/Training"}})
    assert (record["current_title"], record["department"]) == ("HR Business Partner", "HR/Training")
    assert collect.card_to_record(card, "X", {"X|Kiran Arora": {"skip": True}}) is None


def test_experience_extraction():
    assert bio.extract_experience("With two decades of maritime experience, Anurag is a manager.")["total"] == 20
    assert bio.extract_experience("After fifteen years experience on container vessels he came ashore.")["sea"] == 15
    both = bio.extract_experience("He has three decades of experience in the maritime industry, including 14 years at sea.")
    assert (both["total"], both["sea"]) == (30, 14)
    assert bio.extract_experience("He enjoys cricket.") == {}


def test_title_extraction_prefers_current_role_and_ignores_ranks():
    text = ("Sachin sailed for 17 years before joining Synergy as a Marine Superintendent in 2015. "
            "As a Marine Manager and Designated Person Ashore (Tankers), he now leads a team.")
    assert bio.extract_title(text, "Capt. Sachin Bagga").startswith("Marine Manager")
    assert bio.extract_title("As General Manager, Natarajan leads the Vessel Accounts Team.", "Natarajan R") == "General Manager"
    assert bio.extract_title("He spent 16 years at sea as a Marine Engineer on gas carriers.", "V J") is None


def test_join_year():
    assert bio.extract_join_year("Vivek began his career with Synergy in 2014 and has been Technical Manager since 2020.") == 2014
    assert bio.extract_join_year("He joined Synergy as a sailing Master in 2017 and came ashore in 2021.") is None


def test_mine_bylines_takes_shore_titles_and_skips_sea_ranks():
    text = """
        By Mr. Alexander Savio Rodrigues, Technical Manager
        Mr. Harpal Singh (Deputy Technical Superintendent)     Ms. Lynn Leow (Assistant Manager, HSEQA), the winner
        Capt. Ravi Menon (Master) and Mr. Arun Das (Chief Engineer) of MT Example
        3. JO    ARMAN SINGH    GAZ AMARIS
    """
    assert dict(collect.mine_bylines(text)) == {
        "Mr. Alexander Savio Rodrigues": "Technical Manager",
        "Mr. Harpal Singh": "Deputy Technical Superintendent",
        "Ms. Lynn Leow": "Assistant Manager, HSEQA",
    }


def test_fetcher_refuses_linkedin_and_bot_checks(monkeypatch):
    fetcher = collect.Fetcher(delay=0)
    try:
        fetcher.get("https://www.linkedin.com/in/someone")
    except collect.Blocked as blocked:
        assert "LinkedIn" in str(blocked)
    else:
        raise AssertionError("LinkedIn must never be fetched")

    class Response:
        status_code, text, headers, content = 200, "<title>Just a moment...</title>", {"content-type": "text/html; charset=utf-8"}, b""

    class Session:
        headers = {}

        def get(self, url, timeout=0):
            return Response()

    fetcher._session = Session()
    try:
        fetcher.get("https://example.com/team")
    except collect.Blocked as blocked:
        assert "bot check" in str(blocked)
    else:
        raise AssertionError("a challenge page must be reported as blocked, not parsed")


def test_collect_writes_batch(tmp_path, monkeypatch):
    class Offline(collect.Fetcher):
        def get(self, url):
            if not url.endswith("/india/"):
                raise collect.Blocked(f"{url}: offline")
            return TEAM_PAGE

    monkeypatch.setattr(collect, "load_overrides", lambda: {})
    path = collect.collect("synergy", Offline(), out_dir=tmp_path, log=lambda *a: None)
    records = json.loads(path.read_text())
    assert [r["full_name"] for r in records] == ["Capt. Damanjeet Singh Bakshi", "Capt. Shireesh Lall", "Kiran Arora"]


def test_mine_bylines_splits_joint_bylines_and_spaces_honorifics():
    text = ("By Capt. Sumit Bhagat, DPA & Mr. Kamlesh Jha, Senior Technical Superintendent\n\n"
            "welcomed by Mr.S.P. Singh, Managing Director, ESM, and others.\n")
    assert dict(collect.mine_bylines(text)) == {
        "Capt. Sumit Bhagat": "DPA",
        "Mr. Kamlesh Jha": "Senior Technical Superintendent",
        "Mr. S.P. Singh": "Managing Director, ESM",
    }


def test_mine_mentions_marks_own_staff_and_leaves_guests_for_review():
    text = ("Opening the day, Asha Rao, our Fleet Manager, spoke first. Capt Ravi Menon, Head of Fleet Management at "
            "Fednav, followed. Kiran Shah, Senior Vessel Manager of Anglo-Eastern, closed. Sakshi Sahu, Third Officer, "
            "thanked Capt Vinayak Mohla, our Head of Cadet Recruitment and Competency Management.")
    found = {name: (title, own) for name, title, own in collect.mine_mentions(text)}
    assert found["Asha Rao"] == ("Fleet Manager", True)
    assert found["Capt. Ravi Menon"][1] is False
    assert found["Kiran Shah"] == ("Senior Vessel Manager", True)
    assert "Sakshi Sahu" not in found
    assert found["Capt. Vinayak Mohla"][1] is True


def test_india_evidence_needs_whole_words():
    from talent_repo.collect import _INDIA_EVIDENCE
    assert not _INDIA_EVIDENCE.search("he looks forward to shared goals with industry partners")
    assert _INDIA_EVIDENCE.search("graduated from T.S. Chanakya and later worked in Goa")


def test_summary_leaves_out_place_of_birth():
    from talent_repo.bio import professional_summary
    text = professional_summary("Born in Myanmar, Win has an M.Sc in Maritime Studies. He was born in 1970. He leads the fleet team.")
    assert text == "Win has an M.Sc in Maritime Studies. He leads the fleet team."
