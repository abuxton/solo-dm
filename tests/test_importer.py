import json
import subprocess
from pathlib import Path

import pytest
import yaml

from solo_dm.importer import ImportRefused, SourceError, draft_scenario, extract_text
from solo_dm.model_client import ScriptedClient
from solo_dm.scenario import load_scenario

FIX = Path(__file__).parent / "fixtures" / "import"
SENTENCE = "The Lantern Inn sits at the crossroads."


def scripted_replies(public_for_cellar: bool = False) -> list[str]:
    """Replies in call order: scenario, entries, variant, primer, notes."""
    cellar = {"kind": "location", "id": "cellar", "name": "Cellar", "dm": "A smuggler's tunnel."}
    if public_for_cellar:
        cellar["public"] = "A damp cellar."
    return [
        json.dumps(
            {
                "title": "The Lantern Inn",
                "system": "dnd5e-2024",
                "level": 2,
                "home_base": "The Lantern Inn",
                "premise": "Guests vanish at night.",
                "default_goal": "Find the missing guests.",
                "default_action": "Search a room.",
                "variants": ["whatever"],
            }
        ),
        json.dumps(
            {
                "entries": [
                    {
                        "kind": "location",
                        "id": "common",
                        "name": "Common Room",
                        "public": "A warm, smoky room.",
                        "dm": "",
                    },
                    cellar,
                    {
                        "kind": "npc",
                        "id": "mags",
                        "name": "Mags",
                        "public": None,
                        "dm": "The kidnapper.",
                    },
                ]
            }
        ),
        json.dumps(
            {
                "id": "x",
                "name": "Investigators",
                "start": "Start in the common room.",
                "timeline": [{"segment": 1, "title": "Evening", "dm": "A scream upstairs."}],
            }
        ),
        json.dumps({"primer": "You were asked to find the missing guests."}),
        json.dumps({"notes": "Mags did it."}),
    ]


@pytest.fixture
def ignored_root(tmp_path: Path) -> Path:
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    (tmp_path / ".gitignore").write_text("scenarios/local/*\n")
    root = tmp_path / "scenarios" / "local"
    root.mkdir(parents=True)
    return root


def test_extract_md_docx_pdf() -> None:
    for name in ("source.md", "source.docx", "source.pdf"):
        assert SENTENCE in extract_text(FIX / name), name
    assert "Mags" in extract_text(FIX / "source.docx")


def test_extract_unsupported(tmp_path: Path) -> None:
    bad = tmp_path / "module.epub"
    bad.write_text("x")
    with pytest.raises(SourceError, match=".pdf"):
        extract_text(bad)


def test_draft_writes_loadable_scenario(ignored_root: Path) -> None:
    client = ScriptedClient(scripted_replies())
    out = draft_scenario(
        [FIX / "source.md"], "lantern", "investigators", client, out_root=ignored_root
    )
    assert out == ignored_root / "lantern"
    sc = load_scenario(out, "investigators")
    assert sc.player.title == "The Lantern Inn"
    assert sc.player.primer == "You were asked to find the missing guests."
    assert sc.dm.entries["mags"].dm == "The kidnapper."
    assert SENTENCE in client.calls[0][0][-1]["content"]
    assert all(schema is not None for _, schema in client.calls)


def test_draft_defaults_to_dm_only(ignored_root: Path) -> None:
    out = draft_scenario(
        [FIX / "source.md"],
        "lantern",
        "investigators",
        ScriptedClient(scripted_replies()),
        out_root=ignored_root,
    )
    locs = {e["id"]: e for e in yaml.safe_load((out / "locations.yaml").read_text())}
    assert locs["cellar"]["public"] is None
    assert locs["common"]["public"] == "A warm, smoky room."


def test_review_md_lists_public_entries_and_map_warning(ignored_root: Path) -> None:
    out = draft_scenario(
        [FIX / "source.md"],
        "lantern",
        "investigators",
        ScriptedClient(scripted_replies()),
        out_root=ignored_root,
    )
    review = (out / "REVIEW.md").read_text()
    assert "common" in review and "A warm, smoky room." in review
    assert "cellar" in review and "mags" in review
    assert "map" in review.lower()
    assert "solo-dm check" in review


def test_refuses_existing_without_force(ignored_root: Path) -> None:
    draft_scenario(
        [FIX / "source.md"],
        "lantern",
        "investigators",
        ScriptedClient(scripted_replies()),
        out_root=ignored_root,
    )
    with pytest.raises(ImportRefused, match="--force"):
        draft_scenario(
            [FIX / "source.md"],
            "lantern",
            "investigators",
            ScriptedClient(scripted_replies()),
            out_root=ignored_root,
        )
    draft_scenario(
        [FIX / "source.md"],
        "lantern",
        "investigators",
        ScriptedClient(scripted_replies()),
        out_root=ignored_root,
        force=True,
    )


def test_refuses_non_ignored_output(tmp_path: Path) -> None:
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    with pytest.raises(ImportRefused, match="gitignore"):
        draft_scenario(
            [FIX / "source.md"],
            "lantern",
            "investigators",
            ScriptedClient(scripted_replies()),
            out_root=tmp_path / "scenarios",
        )


def test_long_source_is_chunked_and_merged(ignored_root: Path, tmp_path: Path) -> None:
    long_src = tmp_path / "long.md"
    long_src.write_text(("Filler paragraph about the inn.\n\n" * 200) + SENTENCE)
    replies = scripted_replies()
    chunked = []
    for r in replies:
        chunked += [r, r]
    # second chunk's entries add a new location and repeat 'common'
    chunked[3] = json.dumps(
        {
            "entries": [
                {"kind": "location", "id": "common", "name": "Dup", "public": None, "dm": "dup"},
                {
                    "kind": "location",
                    "id": "attic",
                    "name": "Attic",
                    "public": None,
                    "dm": "Dusty.",
                },
            ]
        }
    )
    client = ScriptedClient(chunked)
    out = draft_scenario(
        [long_src], "lantern", "investigators", client, out_root=ignored_root, num_ctx=2000
    )
    ids = [e["id"] for e in yaml.safe_load((out / "locations.yaml").read_text())]
    assert ids == ["common", "cellar", "attic"]
    assert len(client.calls) == 10


def test_encrypted_pdf_gives_clear_error(monkeypatch: pytest.MonkeyPatch) -> None:
    import pypdf
    from pypdf.errors import DependencyError

    class Boom:
        def __init__(self, *a, **k) -> None:  # noqa: ANN002, ANN003
            self.pages = [self]

        def extract_text(self) -> str:
            raise DependencyError("cryptography>=3.1 is required for AES algorithm")

    monkeypatch.setattr(pypdf, "PdfReader", Boom)
    with pytest.raises(SourceError, match="encrypted") as exc:
        extract_text(FIX / "source.pdf")
    assert "cryptography" in str(exc.value)


def test_unreadable_pdf_gives_clear_error(tmp_path: Path) -> None:
    bad = tmp_path / "broken.pdf"
    bad.write_bytes(b"not a pdf at all")
    with pytest.raises(SourceError, match="broken.pdf"):
        extract_text(bad)


def test_unreadable_docx_gives_clear_error(tmp_path: Path) -> None:
    bad = tmp_path / "broken.docx"
    bad.write_bytes(b"not a docx")
    with pytest.raises(SourceError, match="broken.docx"):
        extract_text(bad)


def test_merge_keeps_every_timeline_segment() -> None:
    from solo_dm.importer import _merge

    segs = [{"segment": n, "title": f"S{n}", "dm": "x"} for n in (1, 2, 3, 4)]
    merged = _merge([{"start": "go", "timeline": segs[:3]}, {"start": "", "timeline": segs[2:]}])
    assert [s["segment"] for s in merged["timeline"]] == [1, 2, 3, 4]


def test_draft_keeps_all_segments(ignored_root: Path) -> None:
    replies = scripted_replies()
    replies[2] = json.dumps(
        {
            "id": "x",
            "name": "Investigators",
            "start": "s",
            "timeline": [{"segment": n, "title": f"T{n}", "dm": "d"} for n in (1, 2, 3, 4)],
        }
    )
    out = draft_scenario(
        [FIX / "source.md"],
        "lantern",
        "investigators",
        ScriptedClient(replies),
        out_root=ignored_root,
    )
    assert [s.segment for s in load_scenario(out, "investigators").dm.timeline] == [1, 2, 3, 4]


def test_same_id_in_two_kinds_dropped_and_reported(ignored_root: Path) -> None:
    replies = scripted_replies()
    replies[1] = json.dumps(
        {
            "entries": [
                {
                    "kind": "location",
                    "id": "common",
                    "name": "Common Room",
                    "public": None,
                    "dm": "",
                },
                {
                    "kind": "item",
                    "id": "common",
                    "name": "Common Room",
                    "public": None,
                    "dm": "dup",
                },
                {"kind": "item", "id": "ale", "name": "Ale", "public": None, "dm": "Strong."},
            ]
        }
    )
    out = draft_scenario(
        [FIX / "source.md"],
        "lantern",
        "investigators",
        ScriptedClient(replies),
        out_root=ignored_root,
    )
    items = [e["id"] for e in yaml.safe_load((out / "items.yaml").read_text())]
    assert items == ["ale"]
    assert "common" in (out / "REVIEW.md").read_text().split("Duplicates removed")[1]
    from solo_dm.scenario import check_scenario

    assert check_scenario(out) == []


def test_invalid_json_retried_once(ignored_root: Path) -> None:
    replies = scripted_replies()
    replies.insert(1, '{"entries": [{"id": "a"')  # truncated locations reply, then the good one
    client = ScriptedClient(replies)
    out = draft_scenario(
        [FIX / "source.md"], "lantern", "investigators", client, out_root=ignored_root
    )
    assert load_scenario(out, "investigators").player.title == "The Lantern Inn"
    assert "invalid" in client.calls[2][0][-1]["content"]


def test_invalid_json_twice_is_clean_error_and_keeps_old_draft(ignored_root: Path) -> None:
    from solo_dm.importer import DraftError

    first = draft_scenario(
        [FIX / "source.md"],
        "lantern",
        "investigators",
        ScriptedClient(scripted_replies()),
        out_root=ignored_root,
    )
    (first / "dm_notes.md").write_text("MY HAND EDITS")
    bad = scripted_replies()
    bad[1:1] = ['{"entries": [', '{"entries": [']
    with pytest.raises(DraftError, match="entries"):
        draft_scenario(
            [FIX / "source.md"],
            "lantern",
            "investigators",
            ScriptedClient(bad),
            out_root=ignored_root,
            force=True,
        )
    assert (first / "dm_notes.md").read_text() == "MY HAND EDITS"
    assert not [p for p in ignored_root.iterdir() if p.name.startswith(".lantern")]


def test_entries_classified_in_one_call(ignored_root: Path) -> None:
    client = ScriptedClient(scripted_replies())
    out = draft_scenario(
        [FIX / "source.md"], "lantern", "investigators", client, out_root=ignored_root
    )
    assert len(client.calls) == 5
    schema = json.dumps(client.calls[1][1])
    assert '"location"' in schema and '"npc"' in schema and '"item"' in schema
    locs = [e["id"] for e in yaml.safe_load((out / "locations.yaml").read_text())]
    npcs = yaml.safe_load((out / "npcs.yaml").read_text())
    assert locs == ["common", "cellar"]
    assert [e["id"] for e in npcs] == ["mags"] and "kind" not in npcs[0]
    assert yaml.safe_load((out / "items.yaml").read_text()) == []


def test_entries_instruction_defines_each_kind() -> None:
    from solo_dm.importer import TASKS

    text = {key: instruction for key, _, instruction in TASKS}
    assert set(text) == {"scenario", "entries", "variant", "primer", "notes"}
    e = text["entries"]
    assert "location" in e and "npc" in e and "item" in e
    assert "exactly once" in e
