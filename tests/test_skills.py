"""skills.py: which SKILL.md files this machine has, what is on, and the guides one call gets. Claude is faked."""
import json
import shutil
from pathlib import Path

import pytest

from motio import db, llm, skills, usage


def write(folder: Path, name: str, description: str = "Does a thing", body: str = "The body.", **extra) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    head = "".join(f"{k.replace('_', '-')}: {v}\n" for k, v in extra.items())
    (folder / "SKILL.md").write_text(f"---\nname: {name}\ndescription: {description}\n{head}---\n{body}\n",
                                     encoding="utf-8")
    return folder


@pytest.fixture
def home(tmp_path, monkeypatch):
    """A machine of its own: no skill but the ones a test writes, and Motio's."""
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / ".claude"))
    monkeypatch.delenv("CLAUDE_CODE_PLUGIN_CACHE_DIR", raising=False)
    monkeypatch.setenv("SKILLS", "true")
    shutil.rmtree(skills.folder(), ignore_errors=True)
    skills._picks.clear()
    yield tmp_path
    shutil.rmtree(skills.folder(), ignore_errors=True)


def by_id(home=None) -> dict[str, skills.Group]:
    return {g.id: g for g in skills.groups()}


# ---------- reading a SKILL.md ----------
@pytest.mark.parametrize("front, want", [
    ("name: a\ndescription: Use it: always", {"name": "a", "description": "Use it: always"}),  # not valid YAML
    ('description: "Say \\"hi\\" # not a comment"', {"description": 'Say "hi" # not a comment'}),
    ("description: 'l''heure'  \nname: b # why", {"description": "l'heure", "name": "b"}),
    ("description: >-\n  two\n  lines\nname: c", {"description": "two lines", "name": "c"}),
    ("description: |\n  one\n\n  two", {"description": "one two"}),
    ("description: first\n  goes on\nmetadata:\n  name: other", {"description": "first goes on",
                                                                 "metadata": "name: other"}),
])
def test_split_reads_the_frontmatter_people_write(front, want):
    meta, body = skills.split(f"---\n{front}\n---\nBody\n")
    assert meta == want and body == "Body\n"


def test_split_without_frontmatter_and_with_windows_lines():
    assert skills.split("# Title\ntext") == ({}, "# Title\ntext")
    assert skills.split("\ufeff---\r\nname: a\r\n---\r\nBody") == ({"name": "a"}, "Body")


# ---------- where skills live ----------
def test_every_place_is_found(home):
    claude = home / ".claude"
    write(claude / "skills/hooks", "hooks")
    write(claude / "skills/pack/skills/inner", "inner")
    write(home / ".agents/skills/npx-one", "npx-one")
    write(claude / "skills/synced/org_user/docs", "docs")
    write(claude / "plugins/cache/shop/studio/1.0/skills/a", "a")
    write(claude / "plugins/cache/shop/studio/1.0/more/b", "b")
    (claude / "plugins/cache/shop/studio/1.0/.claude-plugin").mkdir()
    (claude / "plugins/cache/shop/studio/1.0/.claude-plugin/plugin.json").write_text(
        '{"name": "studio", "skills": ["./more", "../../../../outside"]}')
    write(claude / "outside/x", "x")
    (claude / "plugins/installed_plugins.json").write_text(json.dumps({"version": 2, "plugins": {
        "studio@shop": [{"scope": "user", "installPath": str(claude / "plugins/cache/shop/studio/1.0")}]}}))
    for version, name in (("0.9.0", "old"), ("0.10.0", "new")):
        d = claude / f"plugins/synced/org_user/{name}"
        write(d / "skills/same", "same", f"version {version}")
        (d / ".claude-plugin").mkdir()
        (d / ".claude-plugin/plugin.json").write_text(json.dumps({"name": "cloud", "version": version}))
    got = by_id()
    assert [s.name for s in got["personal"].skills.values()] == ["hooks", "inner", "npx-one"]
    assert [s.name for s in got["account"].skills.values()] == ["docs"]
    assert [s.name for s in got["plugin:studio"].skills.values()] == ["studio:a", "studio:b"]
    assert [s.description for s in got["plugin:cloud"].skills.values()] == ["version 0.10.0"]
    assert len(got["builtin"].skills) == 7
    assert got["plugin:studio"].skills["more/b"].id == "plugin:studio/more/b"


def test_a_folder_named_like_a_build_folder_can_be_a_skill(home):
    write(home / "mine/build", "build")
    write(home / "mine/tests/fixture", "fixture")
    assert [p.name for p in skills.find(home / "mine")] == ["build"]


def test_folders_of_this_machine(home):
    write(home / "mine/one", "one")
    gid = skills.add_folder(str(home / "mine"))
    assert [s.name for s in by_id()[gid].skills.values()] == ["one"]
    assert skills.add_folder(f'"{home / "mine"}" ') == gid and len(skills.state()["folders"]) == 1
    skills.switch(f"{gid}/one", False)
    skills.forget(gid)
    assert gid not in by_id() and skills.state()["skills"] == {} and (home / "mine/one/SKILL.md").is_file()
    (home / "empty").mkdir()
    for bad, why in ((home / "empty", "No SKILL.md"), (home / "nope", "not found"), (home, "whole disk"),
                     (home.anchor, "whole disk"), ("relative/path", "not found")):
        with pytest.raises(ValueError, match=why):
            skills.add_folder(str(bad))


def test_only_text_files_inside_the_skill_can_be_read(home):
    d = write(home / ".claude/skills/a", "a")
    (d / "references").mkdir()
    (d / "references/hooks.md").write_text("hooks", encoding="utf-8")
    (d / ".env").write_text("SECRET=1")
    (d / "photo.png").write_bytes(b"x")
    (home / "secret.txt").write_text("no")
    s = by_id()["personal"].skills["a"]
    assert skills.files(s.dir) == ["references/hooks.md"]
    assert skills.read_file(s, "references\\hooks.md") == skills.read_file(s, "/references/hooks.md") == "hooks"
    links = []
    try:
        (d / "link.txt").symlink_to(home / "secret.txt")
        links = ["link.txt"]
    except OSError:  # Windows without the right to make links
        pass
    for bad in ("../../../secret.txt", str(home / "secret.txt"), ".env", "photo.png", "references", "none.md", *links):
        with pytest.raises(LookupError):
            skills.read_file(s, bad)


# ---------- on and off ----------
def test_switches_and_defaults(home):
    claude = home / ".claude"
    write(claude / "skills/auto", "auto", "one")
    write(claude / "skills/by-hand", "by-hand", "two", disable_model_invocation="true")
    write(claude / "plugins/synced/o/p/skills/x", "x")
    (claude / "settings.json").write_text('{"enabledPlugins": {"p@synced": false}}')
    mine = set(skills.active()) - {s.name for s in by_id()["builtin"].skills.values()}
    assert mine == {"auto"}  # the plugin is off in Claude Code, and by-hand is not for Claude to pick
    skills.switch("plugin:p", True)
    skills.switch("personal/by-hand", True)
    skills.switch("personal/auto", False)
    skills.switch("builtin", False)
    assert set(skills.active()) == {"by-hand", "p:x"}
    assert json.loads((claude / "settings.json").read_text()) == {"enabledPlugins": {"p@synced": False}}
    with pytest.raises(LookupError):
        skills.switch("personal/none", True)
    view = skills.overview()
    group = next(g for g in view["groups"] if g["id"] == "personal")
    assert view["on"] and view["active"] == 2 and [s["on"] for s in group["skills"]] == [False, True]


def test_a_set_or_folder_the_owner_added_starts_on(home):
    """Adding it here was the call by hand that its author asks for."""
    write(home / "mine/by-hand", "by-hand", disable_model_invocation="true")
    write(skills.folder() / "sets/a--b/x", "x", "in a set", disable_model_invocation="true")
    skills.add_folder(str(home / "mine"))
    assert {"by-hand", "x"} <= set(skills.active())


def test_one_copy_of_each_text_and_one_name_each(home):
    claude = home / ".claude"
    write(claude / "skills/a", "same")
    write(claude / "skills/b", "same")  # the same text twice
    write(claude / "skills/c", "same", "another text")
    shutil.copytree(skills.BUILTIN / "chart-animation", claude / "skills/chart-animation")
    (claude / "skills/chart-animation/SKILL.md").write_text("---\nname: chart-animation\n---\nnewer", encoding="utf-8")
    got = skills.active()
    assert set(got) >= {"same", "personal/c"} and "personal/b" not in got
    assert got["chart-animation"].id == "personal/chart-animation"  # Motio's own copy gives way
    assert len(got) == 2 + 7
    assert set(skills.active("studio")) == {"same", "personal/c"}  # the Studio prompt has Motio's guides already


# ---------- the guides of one call ----------
@pytest.fixture
def claude(home, monkeypatch):
    """The fast model, answering `box["pick"]`; the prompts it got are in `box["asked"]`."""
    box = {"pick": {"skills": []}, "asked": []}

    def ask(prompt, system, **kw):
        assert kw == {"effort": "low", "light": True}
        box["asked"].append(prompt)
        if isinstance(box["pick"], Exception):
            raise box["pick"]
        return box["pick"]

    monkeypatch.setattr(llm, "ask_json", ask)
    return box


def test_claude_picks_a_few_and_they_are_kept_for_the_project(home, claude):
    for n in "abcde":
        write(home / f".claude/skills/{n}", f"pack:{n}", f"About {n}")
    pid = db.create_project(None, "x", "topic")
    claude["pick"] = {"skills": ["pack:c", "A", "nope", "pack:c", "pack:b", "pack:d"]}
    with usage.context(project_id=pid):
        first = skills.for_call("script", "Sujet : les volcans " + "x" * 5000 + " FIN")
        again = skills.for_call("script", "another prompt")
        skills.for_call("clips", "another task")
    assert list(first.skills) == list(again.skills) == ["pack:c", "pack:a", "pack:b"]
    assert len(claude["asked"]) == 2  # one pick per task
    asked = claude["asked"][0]
    assert "- pack:e: About e" in asked and "les volcans" in asked and asked.count("x") < 2 * skills.EXCERPT
    assert " FIN\n</request>" in asked and skills.TASKS["script"] in asked
    used = skills.state()["used"]
    assert used["personal/c"]["n"] == 2 and used["personal/c"]["project"] == pid
    assert "pack:c, pack:a, pack:b" in db.get_project(pid)["log"]
    skills.switch("personal/c", False)  # a change on the Skills page counts at once
    with usage.context(project_id=pid):
        assert "pack:c" not in skills.for_call("script", "p").skills


def test_a_problem_with_skills_never_stops_a_call(home, claude, monkeypatch):
    write(home / ".claude/skills/a", "a")
    claude["pick"] = llm.LLMError("no credit")
    assert skills.for_call("script", "p") is None
    claude["pick"] = ["a"]  # a bare list is fine too
    assert list(skills.for_call("script", "p").skills) == ["a"]
    claude["pick"] = {"skills": "none"}
    assert skills.for_call("script", "p") is None
    monkeypatch.setenv("SKILLS", "false")
    asked = len(claude["asked"])
    assert skills.for_call("script", "p") is None and len(claude["asked"]) == asked


def test_the_guides_come_before_the_instructions_and_fit(home):
    a = write(home / ".claude/skills/a", "a", body="A" * (skills.SKILL_CHARS + 5))
    write(home / ".claude/skills/b", "b", body="Short.")
    (a / "references").mkdir()
    (a / "references/x.md").write_text("X", encoding="utf-8")
    got = by_id()["personal"].skills
    request = {"model": "m", "max_tokens": 100, "system": "Mine.", "messages": []}
    plain = skills.Guides([got["b"]]).extend(request)
    assert plain["system"][1] == {"type": "text", "text": "Mine.", "cache_control": {"type": "ephemeral"}}
    assert '<guide name="b">\nShort.\n</guide>' in plain["system"][0]["text"]
    assert plain["max_tokens"] == 100 + skills.EXTRA_TOKENS and "tools" not in plain and request["system"] == "Mine."
    both = skills.Guides([got["a"], got["b"]])
    text = both.extend(request)["system"][0]["text"]
    assert "A" * skills.SKILL_CHARS + "\n[cut here" in text and "More files: SKILL.md, references/x.md" in text
    assert both.extend(request)["tools"] == [skills.TOOL] and "read_skill_file" in text


def test_reads_are_limited(home, monkeypatch):
    import types

    d = write(home / ".claude/skills/a", "pack:a")
    (d / "long.md").write_text("L" * 50, encoding="utf-8")
    monkeypatch.setattr(skills, "READ_CHARS", 60)
    monkeypatch.setattr(skills, "READS", 4)
    guides = skills.Guides(list(by_id()["personal"].skills.values()))

    def read(**args):
        call = types.SimpleNamespace(type="tool_use", id="t1", input=args)
        out = guides.answer([types.SimpleNamespace(type="text", text="…"), call])
        assert out["role"] == "user" and len(out["content"]) == 1 and out["content"][0]["tool_use_id"] == "t1"
        return out["content"][0]["content"], out["content"][0].get("is_error", False)

    assert read(skill="a", path="long.md") == ("L" * 50, False)
    assert read(skill="a", path="../b.md") == ("No such file. Its files: long.md", True)
    assert read(skill="z", path="long.md") == ("No such guide. The guides are: pack:a", True)
    assert read(skill="pack:a", path="long.md") == ("L" * 10, False)
    assert read(skill="pack:a", path="long.md")[1]


def test_every_task_of_the_engine_is_known():
    import re

    code = "\n".join(p.read_text(encoding="utf-8") for p in Path(skills.__file__).parent.glob("*.py"))
    named = set(re.findall(r'\btask="(\w+)"', code))
    assert named == set(skills.TASKS)
