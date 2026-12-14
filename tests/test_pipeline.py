import json
import sqlite3

import pytest

from talent_repo import exports, importers, pipeline
from talent_repo.normalize import CompanyRegistry, merge_records, name_key, normalize_place, role_family
from talent_repo.schema import ValidationError, clean_record, redact_contact_details

REGISTRY = CompanyRegistry([
    {"name": "Synergy Marine Group", "aliases": ["Synergy", "Synergy Maritime"]},
    {"name": "Bernhard Schulte Shipmanagement", "aliases": ["BSM", "BSM India"]},
])


def person(**overrides):
    record = {
        "full_name": "Capt. Asha Rao",
        "current_company": "Synergy Maritime Pvt Ltd",
        "current_title": "Marine Superintendent",
        "department": "Marine",
        "office_city": "Cochin",
        "vessel_types": ["VLCC", "chemical tankers"],
        "total_experience_years": "22 years",
        "india_connection": {"status": "confirmed", "evidence": "Based in Kochi office, India"},
        "sources": [{"url": "https://example.com/team", "type": "company_website", "accessed": "2026-12-14"}],
        "confidence": "high",
        "as_of": "2026-12-14",
    }
    record.update(overrides)
    return record


def write_inputs(tmp_path, records, csv_text=None):
    raw, imports = tmp_path / "raw", tmp_path / "imports"
    raw.mkdir()
    imports.mkdir()
    (raw / "batch.json").write_text(json.dumps(records))
    if csv_text:
        (imports / "manual.csv").write_text(csv_text)
    return raw, imports


def test_clean_record_coerces_fields():
    record, warnings = clean_record(person())
    assert record["department"] == "Marine/HSEQ"
    assert record["vessel_types"] == ["Oil Tanker", "Chemical Tanker"]
    assert record["total_experience_years"] == 22
    assert warnings == []


def test_unsourced_record_is_rejected():
    with pytest.raises(ValidationError, match="no usable source URL"):
        clean_record(person(sources=[]))


def test_india_connection_without_evidence_is_downgraded():
    record, warnings = clean_record(person(india_connection={"status": "confirmed"}))
    assert record["india_connection"]["status"] == "unverified"
    assert any("evidence" in warning for warning in warnings)


def test_contact_details_are_redacted_but_year_arithmetic_is_not():
    text, found = redact_contact_details("Call +91 98200 12345 or mail a.b@example.com")
    assert "98200" not in text and "@" not in text
    assert found == ["e-mail address", "phone number"]
    assert redact_contact_details("graduated 1989 (2026-1989 = 37 total)")[1] == []


def test_placeholder_title_is_not_a_title():
    record, _ = clean_record(person(current_title="Not stated in source (contact page)"))
    assert record["current_title"] is None


def test_name_key_strips_honorifics_and_post_nominals():
    assert name_key("Capt. Asha Rao, FNI") == name_key("asha rao") == "asha rao"


def test_company_aliases_resolve():
    assert REGISTRY.canonical("Synergy Maritime Pvt. Ltd.") == "Synergy Marine Group"
    assert REGISTRY.canonical("BSM India – Mumbai SMC") == "Bernhard Schulte Shipmanagement"
    assert REGISTRY.canonical("Some Other Shipping") == "Some Other Shipping"


def test_normalize_place():
    assert normalize_place("Cochin", None) == ("Kochi", "India")
    assert normalize_place(None, "Hong Kong SAR, China") == (None, "Hong Kong")


@pytest.mark.parametrize("title, department, family", [
    ("Senior Technical Superintendent", None, "Technical Superintendent / Vessel Manager"),
    ("Vessel Manager", None, "Technical Superintendent / Vessel Manager"),
    ("Fleet Group Manager", None, "Fleet / Technical Manager"),
    ("Director, Technical", "Technical", "Fleet / Technical Manager"),
    ("DPA / Marine Manager", None, "HSEQ / DPA"),
    ("Marine Superintendent", None, "Marine Superintendent / Manager"),
    ("Crewing Manager", None, "Crewing / Marine HR"),
    ("Vetting Superintendent", None, "Vetting"),
    ("Managing Director", "Management/Leadership", "Leadership"),
])
def test_role_family(title, department, family):
    assert role_family(title, department) == family


def test_merge_prefers_higher_confidence_and_unions_sources():
    low, _ = clean_record(person(current_title="Marine Supt", confidence="low", vessel_types=["LNG"],
                                 sources=[{"url": "https://example.com/snippet"}]))
    high, _ = clean_record(person())
    merged = merge_records(low, high)
    assert merged["current_title"] == "Marine Superintendent"
    assert merged["vessel_types"] == ["Oil Tanker", "Chemical Tanker", "LNG Carrier"]
    assert len(merged["sources"]) == 2


def test_build_dedupes_rejects_and_suppresses(tmp_path):
    raw, imports = write_inputs(tmp_path, [
        person(),
        person(full_name="Asha Rao", confidence="low", sea_rank="Master"),      # duplicate of the first
        person(full_name="No Source", sources=[]),                              # rejected
        person(full_name="No Role", current_title=None),                        # rejected
        person(full_name="Opted Out"),                                          # suppressed
        person(full_name="Ravi", office_city="Chennai"),                        # first names only merge when
        person(full_name="Ravi", office_city="Mumbai"),                         # office and title agree
    ])
    suppressions = tmp_path / "suppressions.json"
    suppressions.write_text(json.dumps([{"full_name": "Opted Out", "company": "Synergy Marine Group"}]))

    result = pipeline.build(raw, imports, suppressions, REGISTRY)

    names = sorted(p["full_name"] for p in result.people)
    assert names == ["Capt. Asha Rao", "Ravi", "Ravi"]
    assert result.merged == 1 and result.suppressed == 1 and len(result.rejected) == 2
    asha = next(p for p in result.people if "Asha" in p["full_name"])
    assert asha["current_company"] == "Synergy Marine Group"
    assert asha["sea_rank"] == "Master"                 # filled in from the duplicate
    assert asha["office_city"] == "Kochi" and asha["based_in_india"]
    assert len({p["id"] for p in result.people}) == 3


def test_first_name_record_folds_into_matching_full_name(tmp_path):
    raw, imports = write_inputs(tmp_path, [
        person(full_name="Shireesh", current_title="Fleet Manager - Crewing Operations", total_experience_years=18),
        person(full_name="Shireesh Lall", current_title="Fleet Manager, Crewing Operations", total_experience_years=None),
        person(full_name="Shireesh Menon", current_title="Technical Superintendent"),
    ])
    result = pipeline.build(raw, imports, tmp_path / "none.json", REGISTRY)
    assert sorted(p["full_name"] for p in result.people) == ["Shireesh Lall", "Shireesh Menon"]
    lall = next(p for p in result.people if p["full_name"] == "Shireesh Lall")
    assert lall["total_experience_years"] == 18


def test_csv_import_accepts_recruiter_style_headers(tmp_path):
    csv_text = (
        "First Name,Last Name,Headline,Company,Location,LinkedIn Profile URL,Vessel Type,Previous Companies\n"
        "Vikram,Nair,Technical Superintendent,BSM India,\"Mumbai, Maharashtra, India\","
        "https://www.linkedin.com/in/example,LNG; LPG,Anglo-Eastern | Second Engineer | 2010-2016\n"
    )
    raw, imports = write_inputs(tmp_path, [], csv_text)
    result = pipeline.build(raw, imports, tmp_path / "none.json", REGISTRY)
    (vikram,) = result.people
    assert vikram["full_name"] == "Vikram Nair"
    assert vikram["current_company"] == "Bernhard Schulte Shipmanagement"
    assert (vikram["office_city"], vikram["office_country"]) == ("Mumbai", "India")
    assert vikram["vessel_types"] == ["LNG Carrier", "LPG Carrier"]
    assert vikram["career_history"][0]["start_year"] == 2010
    assert vikram["previous_companies"] == ["Anglo-Eastern"]
    assert vikram["sources"][0]["type"] == "linkedin_public"


def test_parse_career_history():
    jobs = importers.parse_career_history("Synergy | TSI | 2012-2018; BSM | Fleet Manager | 2018-")
    assert [(j["company"], j["start_year"], j["end_year"]) for j in jobs] == [("Synergy", 2012, 2018), ("BSM", 2018, None)]


def test_exports_are_written_and_queryable(tmp_path):
    raw, imports = write_inputs(tmp_path, [person(profile_summary="</script><b>x</b>")])
    result = pipeline.build(raw, imports, tmp_path / "none.json", REGISTRY)
    paths = exports.write_all(result, tmp_path / "out")

    db = sqlite3.connect(paths["sqlite"])
    assert db.execute("SELECT count(*) FROM people").fetchone() == (1,)
    assert db.execute("SELECT full_name FROM people_fts WHERE people_fts MATCH 'superintendent'").fetchall()
    assert db.execute("SELECT count(*) FROM vessel_types").fetchone() == (2,)

    html = paths["explorer"].read_text()
    assert "Capt. Asha Rao" in html
    assert "</script><b>" not in html          # embedded data cannot close the script tag
    assert "Capt. Asha Rao" in paths["csv"].read_text(encoding="utf-8-sig")
    assert "1 people" in paths["report"].read_text()


def test_title_starting_with_na_is_kept_and_plain_honorifics_are_dropped():
    record, _ = clean_record(person(full_name="Ms. Asha Rao", current_title="Nautical Faculty"))
    assert record["current_title"] == "Nautical Faculty"
    assert record["full_name"] == "Asha Rao"
    assert clean_record(person(full_name="Capt. Asha Rao"))[0]["full_name"] == "Capt. Asha Rao"
    assert clean_record(person(current_title="N/A"))[0]["current_title"] is None


def test_aliases_merge_two_spellings_and_similar_names_are_flagged(tmp_path):
    raw, imports = write_inputs(tmp_path, [
        person(full_name="Niladri Pal", confidence="medium"),
        person(full_name="Niladri Shekhar Pal", confidence="medium"),
        person(full_name="Kumar Shashank"),
        person(full_name="Shashank Kumar"),
    ])
    aliases = tmp_path / "aliases.json"
    aliases.write_text(json.dumps({"_readme": "x", "Synergy|Niladri Pal": "Niladri Shekhar Pal"}))
    result = pipeline.build(raw, imports, tmp_path / "none.json", REGISTRY, aliases)
    names = sorted(p["full_name"] for p in result.people)
    assert names == ["Kumar Shashank", "Niladri Shekhar Pal", "Shashank Kumar"]
    assert [(a, b) for _, a, b in result.possible_duplicates] == [("Kumar Shashank", "Shashank Kumar")]


def test_same_lone_name_and_title_folds_when_one_source_lacks_the_office(tmp_path):
    raw, imports = write_inputs(tmp_path, [
        person(full_name="Srinivasan", current_title="Director, Technical", office_city="Singapore"),
        person(full_name="Srinivasan", current_title="Director, Technical", office_city=None),
        person(full_name="Srinivasan", current_title="Fleet Manager", office_city=None),
    ])
    result = pipeline.build(raw, imports, tmp_path / "none.json", REGISTRY, tmp_path / "none2.json")
    assert sorted((p["current_title"], p["office_city"]) for p in result.people) == [
        ("Director, Technical", "Singapore"), ("Fleet Manager", None)]


def test_companies_named_in_bio_are_listed_apart_from_career_history():
    from talent_repo.pipeline import companies_in_bio
    registry = CompanyRegistry.load()
    record, _ = clean_record({
        "full_name": "Test Person",
        "current_company": "Synergy Marine Group",
        "current_title": "Technical Superintendent",
        "profile_summary": "Joined MOL Synergy in 2020 after shore roles at Great Eastern Shipping and Maersk. "
                           "Earlier in fleet management for a tanker owner.",
        "sources": [{"type": "company_website", "url": "https://example.com/team", "accessed": "2026-12-01"}],
    })
    record["current_company"] = registry.canonical(record["current_company"])
    record["previous_companies"] = ["Maersk"]
    found = companies_in_bio(record, registry)
    assert "The Great Eastern Shipping Company" in found
    assert "MOL" not in found                       # part of the current employer's own name
    assert "Maersk" not in found                    # already in the stated career history
    assert "Fleet Management Limited" not in found  # "fleet management" as plain words


def test_contact_data_sites_are_not_accepted_as_sources():
    base = {"full_name": "Test Person", "current_company": "TORM", "current_title": "Vessel Manager"}
    with pytest.raises(ValidationError):
        clean_record({**base, "sources": [{"url": "https://rocketreach.co/test-person-email_1", "type": "other"}]})
    record, warnings = clean_record({**base, "sources": [
        {"url": "https://www.zoominfo.com/p/Test-Person/1", "type": "other"},
        {"url": "https://www.example.com/team", "type": "company_website"}]})
    assert [s["url"] for s in record["sources"]] == ["https://www.example.com/team"]
    assert any("contact-data" in w for w in warnings)


def test_year_ranges_are_not_redacted_as_phone_numbers():
    text, found = redact_contact_details("Sailed 1996-2007 (11 years); call +91 98765 43210")
    assert "1996-2007 (11 years)" in text and "98765" not in text
    assert found == ["phone number"]


def test_role_family_ignores_ship_management_in_entity_names():
    from talent_repo.normalize import role_family
    # The employer's legal name is not the person's job.
    assert role_family("Head of Procurement, Dockendale Ship Management Group") == "Purchasing / Procurement"
    assert role_family("Managing Director, Wallem Ship Management") == "Leadership"
    assert role_family("Head of Customer Relationship Management") == "Commercial / Chartering"
    # Running the ship-management function still is.
    assert role_family("Managing Director and Head – Ship Management") == "Fleet / Technical Manager"
    assert role_family("General Manager, Ship Management, Greece") == "Fleet / Technical Manager"
