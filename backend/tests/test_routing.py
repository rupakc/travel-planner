import pytest

from app.services.routing import (
    HaversineProvider,
    Leg,
    RouteEstimate,
    RoutingProvider,
    estimate_matrix,
    get_router,
    haversine_km,
)

# Reference coordinates
LONDON = (51.5074, -0.1278)
PARIS = (48.8566, 2.3522)


def test_haversine_known_distance_london_paris():
    d = haversine_km(*LONDON, *PARIS)
    assert d == pytest.approx(343, abs=5)  # ~343 km


def test_haversine_zero_for_identical_points():
    assert haversine_km(*LONDON, *LONDON) == 0.0


def test_haversine_symmetric():
    assert haversine_km(*LONDON, *PARIS) == pytest.approx(haversine_km(*PARIS, *LONDON))


def test_estimate_identical_points_is_zero():
    est = HaversineProvider().estimate(Leg(*LONDON, *LONDON), "walking")
    assert est.distance_km == 0.0
    assert est.duration_min == 0.0
    assert est.source == "haversine"


def test_estimate_rounds_and_sets_fields():
    est = HaversineProvider().estimate(Leg(*LONDON, *PARIS), "driving")
    assert est.mode == "driving"
    assert est.source == "haversine"
    # distance rounded to 2 dp
    assert round(est.distance_km, 2) == est.distance_km
    # duration is a whole number of minutes
    assert est.duration_min == float(int(est.duration_min))


def test_slower_mode_takes_longer_for_same_leg():
    leg = Leg(*LONDON, *PARIS)
    walking = HaversineProvider().estimate(leg, "walking")
    driving = HaversineProvider().estimate(leg, "driving")
    # same straight-line distance, slower speed => longer duration
    assert walking.distance_km == driving.distance_km
    assert walking.duration_min > driving.duration_min


def test_unknown_mode_falls_back_to_default_speed():
    leg = Leg(*LONDON, *PARIS)
    unknown = HaversineProvider().estimate(leg, "teleport")
    walking = HaversineProvider().estimate(leg, "walking")
    assert unknown.duration_min == walking.duration_min


def test_tiny_nonzero_distance_has_at_least_one_minute():
    # ~a few hundred metres apart
    est = HaversineProvider().estimate(
        Leg(51.5074, -0.1278, 51.5090, -0.1278), "driving"
    )
    assert est.distance_km > 0
    assert est.duration_min >= 1


def test_get_router_returns_working_provider():
    router = get_router()
    assert isinstance(router, RoutingProvider)
    est = router.estimate(Leg(*LONDON, *PARIS))
    assert isinstance(est, RouteEstimate)
    assert est.distance_km > 0


def test_estimate_matrix_shape_and_zero_diagonal():
    points = [LONDON, PARIS, (52.5200, 13.4050)]  # + Berlin
    m = estimate_matrix(points, "transit")
    assert len(m) == 3 and all(len(row) == 3 for row in m)
    for i in range(3):
        assert m[i][i].distance_km == 0.0
        assert m[i][i].duration_min == 0.0
    # off-diagonal is symmetric in distance
    assert m[0][1].distance_km == pytest.approx(m[1][0].distance_km)


def test_estimate_matrix_empty():
    assert estimate_matrix([], "walking") == []
