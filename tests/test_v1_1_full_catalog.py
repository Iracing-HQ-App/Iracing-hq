"""Tests for full official iRacing catalog (~193 cars, ~427 tracks), type & ownership filters, and new-purchase detection."""
from __future__ import annotations


def test_full_catalog_size_and_filters(api_client):
    client, env = api_client

    all_cars = client.get("/api/catalog/cars?ownership=all").json()["cars"]
    all_tracks = client.get("/api/catalog/tracks?ownership=all").json()["tracks"]
    assert len(all_cars) >= 180
    assert len(all_tracks) >= 400

    # Filter by car_type
    formula = client.get("/api/catalog/cars?car_type=Formula+%2F+Single+Seater").json()["cars"]
    assert len(formula) >= 15
    assert all(c["car_type"] == "Formula / Single Seater" for c in formula)

    # Scan installed content and test owned vs not_owned
    client.post("/api/settings/scan-content")
    owned_cars = client.get("/api/catalog/cars?ownership=owned").json()["cars"]
    not_owned_cars = client.get("/api/catalog/cars?ownership=not_owned").json()["cars"]
    assert len(owned_cars) >= 2
    assert len(not_owned_cars) > 100
    assert all(c["effective_owned"] is True for c in owned_cars)
    assert all(c["effective_owned"] is False for c in not_owned_cars)

    owned_tracks = client.get("/api/catalog/tracks?ownership=owned").json()["tracks"]
    not_owned_tracks = client.get("/api/catalog/tracks?ownership=not_owned").json()["tracks"]
    assert len(owned_tracks) >= 2
    assert len(not_owned_tracks) > 300
    assert all(t["effective_owned"] is True for t in owned_tracks)
    assert all(t["effective_owned"] is False for t in not_owned_tracks)

    # Simulate buying & downloading a new car (Ferrari 296 GT3 -> ferrari296gt3)
    assert all(c["car_path"] != "ferrari296gt3" for c in owned_cars)
    (env["install_dir"] / "cars" / "ferrari296gt3").mkdir(parents=True)

    # Calling with rescan=true immediately spots the newly purchased car!
    refreshed = client.get("/api/catalog/cars?ownership=owned&rescan=true").json()["cars"]
    assert any(c["car_path"] == "ferrari296gt3" and c["effective_owned"] is True for c in refreshed)


def test_nested_car_folders_like_caterham_detected_as_owned(api_client):
    client, env = api_client
    (env["install_dir"] / "cars" / "caterham" / "caterhamacademy").mkdir(parents=True)
    (env["install_dir"] / "cars" / "caterham" / "caterham420r").mkdir(parents=True)

    owned = client.get("/api/catalog/cars?ownership=owned&rescan=true").json()["cars"]
    by_id = {c["car_id"]: c for c in owned}
    assert 217 in by_id and by_id[217]["car_name"] == "Caterham Academy"
    assert 218 in by_id and by_id[218]["car_name"] == "Caterham 420R"


def test_official_car_detail_and_track_detail_metadata(api_client):
    client, _env = api_client

    car_det = client.get("/api/catalog/car-detail/25").json()
    assert car_det["car"]["car_name"] == "Lotus 79"
    assert car_det["has_image"] is True
    assert car_det["has_logo"] is True
    assert car_det["hp"] is not None

    trk_det = client.get("/api/catalog/track-detail/180").json()
    assert trk_det["track"]["display_name"] == "Oulton Park International"
    assert trk_det["has_official_map"] is True
    assert trk_det["config_length_mi"] > 2.0
    assert trk_det["config_length_km"] > 3.0
    assert trk_det["configs_available"] >= 1

    # Offline graceful fallback when uncached
    m = client.get("/api/catalog/track-map/180?offline=true").json()
    assert m["official"] is False
    assert m["layers"] is None
