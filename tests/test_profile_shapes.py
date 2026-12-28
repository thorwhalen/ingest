"""A profile whose lists, flags or keys have the wrong shape is refused with a message, never read another way."""

import pytest

from ingest.profile import Profile


def _profile(raw=None, knowledge=None):
    data = {"name": "demo", "raw": {"path": "comms", **(raw or {})}}
    if knowledge is not None:
        data["knowledge"] = knowledge
    return Profile.from_dict(data, root="/tmp/hub")


@pytest.mark.parametrize("key", ["never_commit", "also_read_schemas"])
def test_a_list_given_as_one_string_is_refused(key):
    with pytest.raises(ValueError, match=rf"{key}.*list"):
        _profile({"commit": True, key: "recording.txt"})


@pytest.mark.parametrize("value", [["a.txt", 3], [["a.txt"]], {"a": 1}, 7])
def test_a_list_of_something_else_than_strings_is_refused(value):
    with pytest.raises(ValueError, match="never_commit"):
        _profile({"commit": True, "never_commit": value})


def test_lists_of_strings_are_read_as_they_are():
    p = _profile({"commit": True, "never_commit": ["recording*", "*.wav"], "also_read_schemas": ["old/1"]})
    assert p.raw.never_commit == ("recording*", "*.wav") and p.raw.also_read_schemas == ("old/1",)
    assert not p.raw.may_commit("recording.txt") and p.raw.may_commit("notes.md")


@pytest.mark.parametrize("value", ["false", "no", 0, 1])
def test_commit_is_true_or_false_only(value):
    with pytest.raises(ValueError, match="commit"):
        _profile({"commit": value})


def test_an_unknown_key_of_raw_is_refused_and_the_known_ones_named():
    with pytest.raises(ValueError, match=r"\[raw\] has no 'never_comit'.*never_commit"):
        _profile({"never_comit": ["recording*"]})


def test_an_unknown_key_of_knowledge_is_refused_with_a_message():
    with pytest.raises(ValueError, match=r"\[\[knowledge\]\] has no 'audiance'.*audience"):
        _profile(knowledge=[{"path": "kb", "audiance": "shared"}])


@pytest.mark.parametrize("knowledge", [{"path": "kb"}, ["kb"], [{"kind": "kb"}]])
def test_knowledge_of_another_shape_is_refused_with_a_message(knowledge):
    with pytest.raises(ValueError, match="knowledge"):
        _profile(knowledge=knowledge)


def test_entrenched_is_true_or_false_only():
    with pytest.raises(ValueError, match="entrenched"):
        _profile(knowledge=[{"path": "kb", "entrenched": "false"}])


@pytest.mark.parametrize("path", [3, "", ["comms"]])
def test_a_path_is_a_non_empty_string(path):
    with pytest.raises(ValueError, match="path"):
        Profile.from_dict({"name": "demo", "raw": {"path": path}}, root="/tmp/hub")
    with pytest.raises(ValueError, match="path"):
        _profile(knowledge=[{"path": path}])


def test_raw_must_be_a_table():
    with pytest.raises(ValueError, match=r"\[raw\]"):
        Profile.from_dict({"name": "demo", "raw": "comms"}, root="/tmp/hub")


@pytest.mark.parametrize("data", [
    {"distil": {"path": "d", "never_commit": ["recording*"]}},  # the right key in the wrong table
    {"never_commit": ["recording*"]},  # written before the [raw] header
    {"knowlege": [{"path": "kb", "audience": "shared"}]},  # a misspelt table
    {"people": {"acquaint": "p"}},
])
def test_a_key_in_the_wrong_table_or_a_misspelt_table_is_refused(data):
    with pytest.raises(ValueError, match="has no"):
        Profile.from_dict({"name": "demo", "raw": {"path": "comms", "commit": True}, **data}, root="/tmp/hub")


@pytest.mark.parametrize("data", [{"distil": "d"}, {"people": "p"}, {"root": 3}, {"name": 3},
                                  {"distil": {"path": 3}}, {"description": ["x"]}])
def test_tables_and_strings_of_another_type_are_refused_with_a_message(data):
    with pytest.raises(ValueError):
        Profile.from_dict({"name": "demo", "raw": {"path": "comms"}, **data}, root="/tmp/hub")


@pytest.mark.parametrize("retention", [30, ["a"]])
def test_retention_is_a_string(retention):
    with pytest.raises(ValueError, match="retention"):
        _profile({"retention": retention})


def test_a_misspelt_path_is_named():
    with pytest.raises(ValueError, match="paht"):
        Profile.from_dict({"name": "demo", "raw": {"paht": "comms"}}, root="/tmp/hub")


@pytest.mark.parametrize("gate", [{"ask_audiences": "shared"}, {"entrenched_kind": ["plan"]}, {"max_asks": "5"},
                                  {"max_asks": True}, {"digest_kinds": [1]}])
def test_the_gate_table_is_checked(gate):
    with pytest.raises(ValueError, match=r"\[gate\]"):
        Profile.from_dict({"name": "demo", "raw": {"path": "comms"}, "gate": gate}, root="/tmp/hub")


def test_a_documented_gate_table_loads():
    gate = {"ask_confidence": 0.5, "max_asks": 5, "ask_expiry_days": 7, "entrenched_kinds": ["decision", "spec"],
            "digest_kinds": ["skill"], "ask_audiences": ["shared", "public"]}
    assert Profile.from_dict({"name": "demo", "raw": {"path": "comms"}, "gate": gate}, root="/tmp/hub").gate == gate


@pytest.mark.parametrize("data", [{"limits": 0}, {"gate": []}, {"lint": False}, {"distil": False}, {"watch": ""},
                                  {"root": ""}, {"root": False}, {"watch": {"refs": "github:example/demo"}}])
def test_an_empty_or_false_table_or_value_is_refused_not_taken_as_absent(data):
    with pytest.raises(ValueError):
        Profile.from_dict({"name": "demo", "raw": {"path": "comms"}, **data}, root="/tmp/hub")


def test_a_path_of_spaces_and_a_description_of_another_type_are_refused():
    with pytest.raises(ValueError, match="path"):
        _profile({"path": "  "})
    with pytest.raises(ValueError, match="description"):
        _profile(knowledge=[{"path": "kb", "description": 3}])
