from vendii.modules.geo import nearby


def test_kind_classification():
    assert nearby._kind_of({"highway": "bus_stop"}) == "bus_stop"
    assert nearby._kind_of({"public_transport": "platform", "bus": "yes"}) == "bus_stop"
    assert nearby._kind_of({"railway": "tram_stop"}) == "train_station"
    assert nearby._kind_of({"amenity": "clinic"}) == "hospital"
    assert nearby._kind_of({"shop": "convenience"}) == "supermarket"
    assert nearby._kind_of({"amenity": "bench"}) is None


def test_query_covers_every_kind():
    q = nearby._overpass_query(41.3, 19.8, 1500)
    assert q.startswith("[out:json]") and "around:1500,41.3,19.8" in q
    for filters in nearby.KINDS.values():
        for f in filters:
            assert f in q
