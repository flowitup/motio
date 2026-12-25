"""skill_sets.py: which files a set keeps, and installing from GitHub (faked) or from a file."""
import io
import json
import shutil
import tarfile
import time
import zipfile

import httpx
import pytest

from motio import skill_sets as sets
from motio import skills

SKILL = b"---\nname: %s\ndescription: d\n---\nBody\n"


# ---------- links ----------
@pytest.mark.parametrize("text, repo, ref, path", [
    ("owner/name", "owner/name", "HEAD", ""),
    ("https://github.com/owner/name.git", "owner/name", "HEAD", ""),
    ("https://github.com/owner/name/?tab=readme#top", "owner/name", "HEAD", ""),
    ("https://github.com/owner/na.me/tree/dev/skills/hooks/", "owner/na.me", "dev", "skills/hooks"),
    ("https://github.com/owner/name/blob/main/skills/hooks/SKILL.md", "owner/name", "main", "skills/hooks"),
    ("https://github.com/owner/name/blob/main/SKILL.md", "owner/name", "main", ""),
    ("npx skills add owner/name --skill hooks", "owner/name", "HEAD", ""),
    ("/plugin marketplace add owner/name", "owner/name", "HEAD", ""),
])
def test_links_people_paste(text, repo, ref, path):
    assert sets.parse(text) == sets.Source(repo, ref, path)


@pytest.mark.parametrize("text", ["", "hooks", "https://example.com/owner/name", "https://github.com/owner", "../../x"])
def test_not_a_repository(text):
    with pytest.raises(ValueError, match="Not a GitHub repository"):
        sets.parse(text)


def test_the_catalogue_is_consistent():
    rows = sets.catalogue()
    slugs = [sets.Source(c["repo"]).slug for c in rows]
    assert len(rows) == len(set(slugs)) == 21
    assert {c["repo"] for c in rows if c.get("restricted")} == {"Vincentwei1021/video-talkcraft",
                                                              "Vincentwei1021/anything2explainer"}
    assert all(sets.parse(c["repo"]).repo == c["repo"] and c["licence"] and c["title"] for c in rows)


# ---------- what is kept ----------
def names(*paths: str, size: int = 10) -> dict[str, int]:
    return {p: size for p in paths}


def test_only_the_text_of_the_skill_folders_is_kept():
    got = sets.wanted({**names("README.md", "LICENSE", "skills/a/SKILL.md", "skills/a/ref/x.md", "skills/a/photo.png",
                               "skills/a/.cache/y.md", "skills/a/tests/t.md", "skills/build/SKILL.md", "docs/z.md",
                               ".claude/skills/dev/SKILL.md", "tests/skills/fake/SKILL.md"),
                       "skills/a/big.json": sets.MAX_FILE + 1}, "repo")
    assert got == {"LICENSE": "LICENSE", "skills/a/SKILL.md": "a/SKILL.md", "skills/a/ref/x.md": "a/ref/x.md",
                   "skills/build/SKILL.md": "build/SKILL.md"}


def test_a_skill_at_the_root_takes_the_name_of_the_repository():
    got = sets.wanted(names("SKILL.md", "references/a.md", "skills/same/SKILL.md", ".github/x.md"), "repo")
    assert got == {"SKILL.md": "repo/SKILL.md", "references/a.md": "repo/references/a.md",
                   "skills/same/SKILL.md": "repo/skills/same/SKILL.md"}


def test_hidden_skills_count_when_there_are_no_others_and_names_stay_apart():
    got = sets.wanted(names(".claude/skills/a/SKILL.md", ".agents/skills/a/SKILL.md"), "repo")
    assert sorted(got.values()) == ["a-2/SKILL.md", "a/SKILL.md"]
    assert sets.wanted(names("README.md"), "repo") == {}


def test_only_and_extra_files():
    sizes = names("p/s/SKILL.md", "other/SKILL.md", "GUIDE.md", "styles/x/STYLE.md", "styles/x/demo.html")
    got = sets.wanted(sizes, "repo", ("p/s",), ("GUIDE.md", "styles/*/STYLE.md"))
    assert got == {"p/s/SKILL.md": "s/SKILL.md", "GUIDE.md": "s/library/GUIDE.md",
                   "styles/x/STYLE.md": "s/library/styles/x/STYLE.md"}


def test_a_set_is_never_huge():
    many = {"a/SKILL.md": 10, **{f"a/{i:04}.md": 10 for i in range(sets.MAX_FILES + 50)}, "b/SKILL.md": 10}
    got = sets.wanted(many, "repo")
    assert len(got) == sets.MAX_FILES and {"a/SKILL.md", "b/SKILL.md"} <= set(got)
    heavy = {"a/SKILL.md": 10, **{f"a/{i:04}.md": sets.MAX_FILE for i in range(100)}}
    assert sum(heavy[p] for p in sets.wanted(heavy, "repo")) <= sets.MAX_BYTES


# ---------- installing ----------
@pytest.fixture
def github(monkeypatch):
    """GitHub with the repositories of `box["repos"]` ({repo: {path: bytes}}); `box["asked"]` counts requests by host.
    `box["api"]` = False: the API's hourly limit is reached."""
    box = {"repos": {}, "asked": [], "api": True, "raw": 200, "version": "v1"}

    def handler(req: httpx.Request) -> httpx.Response:
        host, path = req.url.host, req.url.path.strip("/")
        box["asked"].append(host)
        repo = "/".join(path.split("/")[1:3] if host.startswith("api") else path.split("/")[:2])
        files = box["repos"].get(repo)
        if host.startswith("api") and not box["api"]:
            return httpx.Response(403, json={"message": "API rate limit exceeded"})
        if files is None:
            return httpx.Response(404)
        if host.startswith("api"):
            return httpx.Response(200, json={"sha": box["version"], "truncated": False, "tree": [
                *({"path": p, "type": "blob", "mode": "100644", "size": len(b)} for p, b in files.items()),
                {"path": "skills/link/SKILL.md", "type": "blob", "mode": "120000", "size": 3},
                {"path": "skills", "type": "tree"}]})
        if host.startswith("raw"):
            return httpx.Response(box["raw"], content=files.get(path.split("/", 3)[3], b""))
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w:gz", format=tarfile.PAX_FORMAT,
                          pax_headers={"comment": box["version"]}) as tar:
            for p, b in files.items():
                info = tarfile.TarInfo(f"name-abc/{p}")
                info.size = len(b)
                tar.addfile(info, io.BytesIO(b))
        return httpx.Response(200, content=buf.getvalue())

    monkeypatch.setattr(sets, "_transport", httpx.MockTransport(handler))
    monkeypatch.setattr(sets, "_jobs", {})
    shutil.rmtree(skills.folder(), ignore_errors=True)
    yield box
    shutil.rmtree(skills.folder(), ignore_errors=True)


def finish(slug: str) -> dict:
    end = time.time() + 5
    while time.time() < end:
        job = next(j for j in sets.jobs() if j["slug"] == slug)
        if job["status"] != "running":
            return job
        time.sleep(0.01)
    raise AssertionError("the download did not finish")


def kept(slug: str) -> list[str]:
    root = sets.folder() / slug
    return sorted(p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file())


REPO = {"LICENSE": b"The MIT License (MIT)\n\nMIT License", "skills/a/SKILL.md": SKILL % b"a",
        "skills/a/ref/x.md": b"X", "skills/b/SKILL.md": SKILL % b"b", "big/movie.mp4": b"\0" * 1000}


@pytest.mark.parametrize("api, big, hosts", [
    (True, 10**9, ["api.github.com", "codeload.github.com"]),  # a small repository: one archive
    (True, 500, ["api.github.com", *["raw.githubusercontent.com"] * 4]),  # a big one: only the files of its skills
    (False, 500, ["api.github.com", "codeload.github.com"]),  # the API has reached its limit
])
def test_install_from_github(github, monkeypatch, api, big, hosts):
    monkeypatch.setattr(sets, "BIG", big)
    github.update(api=api)
    github["repos"]["o/n"] = REPO
    slug = sets.start("https://github.com/o/n")
    assert finish(slug) == {"slug": "o--n", "title": "o/n", "status": "done", "message": "Installed: 2 skills",
                            "error": None}
    assert github["asked"] == hosts
    assert kept(slug) == ["LICENSE", "a/SKILL.md", "a/ref/x.md", "b/SKILL.md", "motio.json"]
    info = json.loads((sets.folder() / slug / "motio.json").read_text(encoding="utf-8"))
    assert (info["repo"], info["version"], info["licence"], info["restricted"]) == ("o/n", "v1", "MIT", False)
    group = next(g for g in skills.groups() if g.id == "set:o--n")
    assert [s.name for s in group.skills.values()] == ["n:a", "n:b"]


def test_update_replaces_the_files_only_when_the_repository_changed(github):
    github["repos"]["o/n"] = REPO
    finish(sets.start("o/n"))
    github["asked"].clear()
    assert finish(sets.update("o--n"))["message"] == "Already up to date" and github["asked"] == ["api.github.com"]
    github["api"] = False
    assert finish(sets.update("o--n"))["message"] == "Already up to date"  # read from the start of the archive
    github.update(api=True, version="v2")
    github["repos"]["o/n"] = {"skills/a/SKILL.md": SKILL % b"a"}
    sets.update_all()
    assert finish("o--n")["message"] == "Installed: 1 skill"
    assert not (sets.folder() / "o--n/b").exists()
    github["repos"]["o/n"] = {"README.md": b"no more skills"}
    github["version"] = "v3"
    assert finish(sets.update("o--n"))["error"] == "No SKILL.md found in o/n"
    assert (sets.folder() / "o--n/a/SKILL.md").is_file()  # the old one still works
    assert [p.name for p in sets.folder().iterdir()] == ["o--n"]


def test_failures_say_why(github, monkeypatch):
    assert "Not found on GitHub: o/none" in finish(sets.start("o/none"))["error"]
    github["api"] = False
    assert "Not found on GitHub: o/none" in finish(sets.start("o/none"))["error"]
    github["repos"]["o/n"] = REPO
    monkeypatch.setattr(sets, "MAX_TEXT", 20)
    assert "Too big" in finish(sets.start("o/n"))["error"]

    def down(req):
        raise httpx.ConnectError("offline")

    monkeypatch.setattr(sets, "_transport", httpx.MockTransport(down))
    assert finish(sets.start("o/n"))["error"] == "Could not download from GitHub: offline"
    assert not sets.folder().exists() or list(sets.folder().iterdir()) == []


@pytest.mark.parametrize("address", ["http://codeload.github.com/x", "https://example.com/x", "https://github.com.evil.org",
                                     "https://notgithub.com/x"])
def test_a_redirect_never_leaves_github(github, monkeypatch, address):
    asked = []

    def moved(req):
        asked.append(req.url.host)
        return httpx.Response(302, headers={"location": address})

    monkeypatch.setattr(sets, "_transport", httpx.MockTransport(moved))
    assert "is not GitHub" in finish(sets.start("o/n"))["error"] and asked == ["api.github.com"]


def test_a_renamed_repository_is_followed(github, monkeypatch):
    github["repos"]["o/new"] = REPO
    inside = sets._transport.handler
    monkeypatch.setattr(sets, "_transport", httpx.MockTransport(lambda req: inside(req) if "/new/" in req.url.path else
                        httpx.Response(301, headers={"location": str(req.url).replace("/old/", "/new/")})))
    assert finish(sets.start("o/old"))["message"] == "Installed: 2 skills"


def test_too_many_files_asked_falls_back_to_the_archive(github, monkeypatch):
    monkeypatch.setattr(sets, "BIG", 500)
    github["raw"] = 429
    github["repos"]["o/n"] = REPO
    assert finish(sets.start("o/n"))["status"] == "done" and github["asked"][-1] == "codeload.github.com"


def test_install_all_leaves_out_the_restricted_sets(github, monkeypatch):
    rows = [{"repo": "o/n", "title": "One", "what": "", "licence": "MIT"},
            {"repo": "o/nc", "title": "Two", "what": "", "licence": "PolyForm Noncommercial", "restricted": True}]
    monkeypatch.setattr(sets, "catalogue", lambda: rows)
    github["repos"] = {"o/n": REPO, "o/nc": REPO}
    sets.start_all()
    assert finish("o--n")["title"] == "One" and [j["slug"] for j in sets.jobs()] == ["o--n"]
    assert [(c["slug"], c["installed"]) for c in sets.overview()["catalogue"]] == [("o--n", True), ("o--nc", False)]
    github["asked"].clear()
    sets.start_all()  # nothing left to install
    assert github["asked"] == []
    finish(sets.start("O/NC"))  # one by one it can be installed, whatever the case of its name
    assert json.loads((sets.folder() / "o--nc/motio.json").read_text(encoding="utf-8"))["restricted"] is True


def test_remove_forgets_the_switches(github):
    github["repos"]["o/n"] = REPO
    finish(sets.start("o/n"))
    skills.switch("set:o--n/a", False)
    sets.remove("o--n")
    assert not (sets.folder() / "o--n").exists() and skills.state()["skills"] == {} and sets.jobs() == []
    for bad in ("o--n", "..", "../sets", ""):
        with pytest.raises(LookupError):
            sets.remove(bad)


# ---------- files ----------
def test_add_a_file(github):
    assert sets.add_file("My Skill.md", io.BytesIO(SKILL % b"hook writer")) == "file--hook-writer"
    assert (sets.folder() / "file--hook-writer/hook-writer/SKILL.md").is_file()
    z = io.BytesIO()
    with zipfile.ZipFile(z, "w") as f:
        f.writestr("pack/a/SKILL.md", SKILL % b"a")
        f.writestr("pack/a/../../../../evil.md", b"x")
        f.writestr("pack/a/C:/evil.md", b"x")
        f.writestr("pack/a/pic.png", b"x")
    z.seek(0)
    assert sets.add_file("pack.skill", z) == "file--pack"
    assert kept("file--pack") == ["a/C_/evil.md", "a/SKILL.md", "motio.json"]
    with pytest.raises(ValueError, match="from a file"):
        sets.update("file--pack")
    with pytest.raises(ValueError, match="Not a skill file"):
        sets.add_file("x.zip", io.BytesIO(b"nope"))
    z = io.BytesIO()
    with zipfile.ZipFile(z, "w") as f:
        f.writestr("readme.md", b"x")
    z.seek(0)
    with pytest.raises(ValueError, match="No SKILL.md"):
        sets.add_file("x.zip", z)
