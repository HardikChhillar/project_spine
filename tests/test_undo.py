from tests.test_platform import new, ok


def marked(people):
    c = people["owner"]
    pid, u = new(c)
    ok(c.post(u + "/drawing/sample"))
    ok(c.post(u + "/scale", json={"page": 0, "points": [[0, 0], [100, 0]], "metres": 10}))
    for _ in range(2):
        v = ok(c.post(u + "/mark", json={"page_num": 0, "kind": "area", "points": [[0, 0], [100, 0], [100, 50], [0, 50]], "activity_id": "ACT-012"}))
    return c, u, v


def back(c, u):
    return ok(c.post(u + "/undo", json={"rev": ok(c.get(u))["rev"]}))


PARTS = ("drawing", "scales", "scale_refs", "annotations", "measurements", "overrides", "progress")


def same(a, b):
    return all(a[k] == b[k] for k in PARTS) and a["preview"]["total"] == b["preview"]["total"]


def test_remove_all_and_undo(people):
    c, u, v = marked(people)
    typed = ok(c.post(u + "/items", json={"description": "12mm cement plaster 1:6", "measure_as": "sqm", "length": 5, "height": 2}))
    gone = ok(c.delete(u + "/marks/0"))
    assert len(gone["measurements"]) == 1 and gone["scales"] == v["scales"]  # typed items and the scale stay
    assert c.delete(u + "/marks/0").status_code == 400
    assert gone["undo"] and same(back(c, u), typed)
    assert same(back(c, u), v)


def test_undo_covers_scale_edit_delete_and_a_replaced_drawing(people):
    c, u, v = marked(people)
    iid = v["measurements"][0]["item_id"]
    ok(c.post(u + "/scale", json={"page": 0, "points": [[0, 0], [100, 0]], "metres": 5}))
    assert same(back(c, u), v)
    ok(c.delete(f"{u}/items/{iid}"))
    assert same(back(c, u), v)
    ok(c.post(u + "/drawing/sample"))
    assert same(back(c, u), v)
    assert c.get(u + "/page/0").status_code == 200


def test_undo_leaves_rates_and_stops_at_the_start(people):
    c, u, v = marked(people)
    ok(c.post(u + "/rates/ACT-012", json={"rate": 1234, "source": "quote"}))
    v = back(c, u)
    assert v["rates"]["ACT-012"]["rate"] == 1234 and len(v["measurements"]) == 1
    back(c, u)
    assert back(c, u)["undo"] is None
    assert c.post(u + "/undo", json={"rev": ok(c.get(u))["rev"]}).status_code == 400


def test_undo_needs_permission_and_the_current_version(people):
    c, u, v = marked(people)
    assert people["viewer"].post(u + "/undo", json={"rev": v["rev"]}).status_code == 403
    assert people["viewer"].delete(u + "/marks/0").status_code == 403
    assert c.post(u + "/undo", json={"rev": v["rev"] - 1}).status_code == 409


def test_another_change_to_the_same_parts_ends_the_undo_list(people):
    from backend.modules import boq
    c, u, v = marked(people)
    owner = ok(c.get("/api/auth/me")) if c.get("/api/auth/me").status_code == 200 else None
    user = (owner or {}).get("user", owner) or {"id": 1, "name": "Owner", "role": "owner"}
    after = boq.change(int(u.split("/")[3]), user, "design.to_boq", lambda s: (s["measurements"].pop(), {})[1])
    assert after["undo"] is None
