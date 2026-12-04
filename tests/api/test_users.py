"""Each signed-in person has their own documents and profile (the X-FirstPaycheck-User header)."""
import pytest

ANA = {"X-FirstPaycheck-User": "google-1001"}
BEN = {"X-FirstPaycheck-User": "google-1002"}
SALARY = "offer_letter.pdf:offer.annual_salary"


def test_one_persons_documents_are_invisible_to_another(client, tmp_path):
    assert client.post("/documents/samples", headers=ANA).status_code == 200
    assert len(client.get("/documents", headers=ANA).json()) == 3
    assert len(client.get("/fields", headers=ANA).json()) == 51
    # Ben, and the no-sign-in local user, see nothing of Ana's.
    for other in (BEN, {}):
        assert client.get("/documents", headers=other).json() == []
        assert client.get("/fields", headers=other).json() == []
        assert client.get("/documents/offer_letter.pdf/pages/1", headers=other).status_code == 404
        assert client.get("/search", params={"q": "salary"}, headers=other).json() == []
        assert client.post("/fields/confirm", json={"fields": [{"id": SALARY}]}, headers=other).status_code == 404
    assert (tmp_path / "users" / "google-1001" / "firstpaycheck.sqlite").is_file()


def test_profiles_confirmations_and_plans_are_per_person(client, quiz):
    for who in (ANA, BEN):
        client.post("/documents/samples", headers=who)
    ids = [f["id"] for f in client.get("/fields", headers=ANA).json()]
    client.post("/fields/confirm", json={"fields": [{"id": i} for i in ids]}, headers=ANA)
    client.patch("/profile", json=quiz, headers=ANA)

    assert client.get("/profile", headers=ANA).json()["city"] == "Denver"
    assert client.get("/profile", headers=BEN).json()["city"] is None
    ana, ben = (client.get("/plan", headers=who).json() for who in (ANA, BEN))
    assert ana["sections"]["paycheck"]["status"] == "ok"
    assert ben["sections"]["paycheck"]["status"] == "blocked" and ben["ready"]["fields_confirmed"] == 0


def test_chat_answers_from_the_askers_own_documents(client, quiz):
    import json
    client.post("/documents/samples", headers=ANA)
    ids = [f["id"] for f in client.get("/fields", headers=ANA).json()]
    client.post("/fields/confirm", json={"fields": [{"id": i} for i in ids]}, headers=ANA)
    client.patch("/profile", json=quiz, headers=ANA)

    def ask(who):
        with client.stream("POST", "/chat", json={"question": "What hits my account every two weeks?"}, headers=who) as r:
            return [json.loads(line[6:]) for line in r.iter_lines() if line.startswith("data: ")][-1]

    assert "$3,461.54" in ask(ANA)["answer"]
    ben = ask(BEN)
    assert "$" not in ben["answer"] and ben["tool_calls"][0]["result"] == []      # his search finds no pages


def test_start_over_deletes_only_your_own_files(client, tmp_path):
    for who in (ANA, BEN):
        client.post("/documents/samples", headers=who)
        client.patch("/profile", json={"city": "Denver"}, headers=who)
    assert client.delete("/data", headers=ANA).json() == {"ok": True}
    assert client.get("/documents", headers=ANA).json() == []
    assert client.get("/profile", headers=ANA).json()["city"] is None
    assert len(client.get("/documents", headers=BEN).json()) == 3
    assert client.get("/profile", headers=BEN).json()["city"] == "Denver"
    assert (tmp_path / "api_token").is_file()


def test_no_header_means_the_local_files_in_data(client, tmp_path):
    client.post("/documents/samples")
    client.patch("/profile", json={"city": "Denver"})
    assert (tmp_path / "firstpaycheck.sqlite").is_file() and (tmp_path / "profile.json").is_file()
    assert len(client.get("/documents", headers={"X-FirstPaycheck-User": "local"}).json()) == 3


@pytest.mark.parametrize("bad", ["../local", "..", "a/b", "a b", "ana@example.com", "x" * 65, ".hidden", "a\\b", "%2e%2e"])
def test_an_id_that_is_not_a_plain_name_is_refused(client, tmp_path, bad):
    """The id becomes a folder name, so nothing that could leave data/users/ gets through."""
    assert client.get("/documents", headers={"X-FirstPaycheck-User": bad}).status_code == 400
    assert client.post("/documents/samples", headers={"X-FirstPaycheck-User": bad}).status_code == 400
    assert sorted(p.name for p in tmp_path.iterdir()) == ["api_token"]


def test_the_user_header_is_worthless_without_the_token(anonymous):
    assert anonymous.get("/documents", headers=ANA).status_code == 401
