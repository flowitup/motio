"""llm.py: the Anthropic client is faked, so no test needs a key or the network."""
import types

import anthropic
import pytest

from motio import db, llm, settings, skills, usage


class FakeStream:
    def __init__(self, msg):
        self.msg = msg

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def get_final_message(self):
        return self.msg


def message(text="{\"a\": 1}", stop="end_turn", tin=1000, tout=500):
    return types.SimpleNamespace(
        content=[types.SimpleNamespace(type="thinking", thinking=""), types.SimpleNamespace(type="text", text=text)],
        stop_reason=stop, usage=types.SimpleNamespace(input_tokens=tin, output_tokens=tout,
                                                      cache_creation_input_tokens=0, cache_read_input_tokens=0))


@pytest.fixture
def fake_api(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
    sent: list[dict] = []
    box = {"msg": message(), "error": None, "next": []}  # "next": the answers (or errors) to give first, in order

    class FakeClient:
        def __init__(self, **kw):
            sent.append({"client": kw})
            self.messages = self

        def stream(self, **kw):
            sent.append(kw)
            answer = box["next"].pop(0) if box["next"] else box["error"] or box["msg"]
            if isinstance(answer, Exception):
                raise answer
            return FakeStream(answer)

    monkeypatch.setattr(anthropic, "Anthropic", FakeClient)
    return sent, box


def test_main_and_fast_models_and_aliases(monkeypatch):
    assert llm.model_for() == "claude-opus-5-5" and llm.model_for(light=True) == "claude-haiku-5-5"
    monkeypatch.setenv("LLM_MODEL", "sonnet")
    monkeypatch.setenv("LLM_MODEL_FAST", "claude-sonnet-5-5")
    assert llm.model_for() == "claude-sonnet-5-5" and llm.model_for(light=True) == "claude-sonnet-5-5"
    assert llm.model_for(model="claude-opus-4-8") == "claude-opus-4-8"


def test_no_key_is_a_clear_error(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with pytest.raises(llm.LLMError, match="ANTHROPIC_API_KEY"):
        llm.complete("hi", "sys")


def test_complete_sends_the_request_and_returns_only_the_text(fake_api):
    sent, _ = fake_api
    assert llm.complete("bonjour", "system text", effort="low") == "{\"a\": 1}"
    req = sent[-1]
    assert req["model"] == "claude-opus-5-5" and req["system"] == "system text"
    assert req["messages"] == [{"role": "user", "content": "bonjour"}]
    assert req["output_config"] == {"effort": "low"} and "thinking" not in req and "temperature" not in req
    assert sent[0]["client"]["api_key"] == "sk-ant-test"


def test_effort_is_not_sent_to_a_model_that_rejects_it(fake_api, monkeypatch):
    sent, _ = fake_api
    monkeypatch.setenv("LLM_MODEL", "claude-haiku-4-5")
    llm.complete("x", "y", effort="low")
    assert "output_config" not in sent[-1]


def test_ask_json_uses_the_fast_model_for_light_work(fake_api):
    sent, _ = fake_api
    assert llm.ask_json("p", "s", effort="low", light=True) == {"a": 1}
    assert sent[-1]["model"] == "claude-haiku-5-5"


def test_ask_json_asks_again_once_when_the_answer_is_not_json(fake_api):
    sent, box = fake_api
    box["msg"] = message("pas de json")
    with pytest.raises(llm.LLMError, match="Invalid JSON"):
        llm.ask_json("p", "s")
    assert len([s for s in sent if "messages" in s]) == 2
    assert "RAPPEL" in sent[-1]["messages"][0]["content"]


def test_a_cut_answer_fails_at_once_without_asking_again(fake_api):
    sent, box = fake_api
    box["msg"] = message('{"lines": [', stop="max_tokens")
    with pytest.raises(llm.LLMError, match="tokens"):
        llm.ask_json("p", "s")
    assert len([s for s in sent if "messages" in s]) == 1


def test_parse_json_ignores_words_with_braces_after_the_value():
    assert llm.parse_json('Voici : {"a": 1} (fin {de réponse})') == {"a": 1}


def test_refusal_and_empty_truncation_raise(fake_api):
    _, box = fake_api
    box["msg"] = message("", stop="refusal")
    with pytest.raises(llm.LLMError, match="declined"):
        llm.complete("p", "s")
    box["msg"] = message("", stop="max_tokens")
    with pytest.raises(llm.LLMError, match="tokens"):
        llm.complete("p", "s")


def test_api_errors_become_readable_llm_errors(fake_api):
    import httpx
    _, box = fake_api
    req = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
    resp = httpx.Response(401, request=req)
    box["error"] = anthropic.AuthenticationError("bad", response=resp, body=None)
    with pytest.raises(llm.LLMError, match="refused"):
        llm.complete("p", "s")
    box["error"] = anthropic.APIConnectionError(request=req)
    with pytest.raises(llm.LLMError, match="Could not reach"):
        llm.complete("p", "s")


def test_each_call_is_recorded_with_its_cost_in_the_project(fake_api):
    p = db.create_project(None, "x", "topic")
    before = db.usage_sum(0, project_id=p, kind="llm")[1]
    with usage.context(project_id=p):
        llm.complete("p", "s")  # 1000 in + 500 out on Opus 5.5 = 4 + 10 per 1000 tokens... = $0.014
    assert db.usage_sum(0, project_id=p, kind="llm")[1] - before == pytest.approx(0.014)
    assert usage.for_project(p)["usd"] >= 0.014


def test_price_table_matches_the_model_family():
    assert usage.llm_cost("claude-opus-5-5", 1_000_000, 0) == pytest.approx(4.0)
    assert usage.llm_cost("claude-opus-4-8", 0, 1_000_000) == pytest.approx(25.0)
    assert usage.llm_cost("claude-haiku-5-5", 1_000_000, 1_000_000) == pytest.approx(0.6)
    assert usage.llm_cost("claude-sonnet-5-5", 1_000_000, 0) == pytest.approx(2.0)
    assert usage.llm_cost("claude-unknown-9", 1_000_000, 0) == pytest.approx(3.0)
    assert usage.llm_cost("claude-opus-5-6", 1_000_000, 0) == pytest.approx(4.0)
    assert usage.llm_cost("claude-fable-5-2", 1_000_000, 0) == pytest.approx(8.0)


def test_cached_tokens_have_their_own_price():
    assert usage.llm_cost("claude-opus-5-5", 0, 0, cache_write=1_000_000) == pytest.approx(5.0)
    assert usage.llm_cost("claude-opus-5-5", 0, 0, cache_read=1_000_000) == pytest.approx(0.2)
    assert usage.llm_cost("claude-fable-5-2", 0, 0, cache_read=1_000_000) == pytest.approx(0.2)
    assert usage.llm_cost("claude-haiku-5-5", 0, 0, cache_read=1_000_000) == pytest.approx(0.01)


# ---------- skills in a writing call (motio/skills.py) ----------
@pytest.fixture
def guides(tmp_path, monkeypatch):
    """One skill with a reference file, picked for every task; `asked` holds the tasks."""
    (tmp_path / "SKILL.md").write_text("---\nname: hooks\n---\nStart with a question.", encoding="utf-8")
    (tmp_path / "more.md").write_text("Ten good hooks", encoding="utf-8")
    asked = []

    def pick(task, prompt):
        asked.append((task, prompt))
        return skills.Guides([skills.Skill("personal/hooks", "hooks", tmp_path, "", False, "d")])

    monkeypatch.setattr(skills, "for_call", pick)
    return asked


def reading(path="more.md"):
    msg = message("Let me look.", stop="tool_use")
    msg.content.append(types.SimpleNamespace(type="tool_use", id="t1", name="read_skill_file",
                                             input={"skill": "hooks", "path": path}))
    return msg


def requests(sent):
    return [s for s in sent if "messages" in s]


def test_a_writing_call_gets_the_skills_and_can_read_their_files(fake_api, guides):
    sent, box = fake_api
    ask = reading()
    box["next"] = [ask]
    assert llm.ask_json("the prompt", "Write in French.", effort="low", task="script") == {"a": 1}
    assert guides == [("script", "the prompt")]
    first, second = requests(sent)
    assert "Start with a question." in first["system"][0]["text"] and first["system"][1]["text"] == "Write in French."
    assert first["tools"] == second["tools"] and first["system"] == second["system"]  # what is cached stays the same
    assert first["output_config"] == {"effort": "low"} and first["cache_control"] == {"type": "ephemeral"}
    assert first["messages"] == [{"role": "user", "content": "the prompt"}] and "tool_choice" not in second
    assert second["messages"][1] == {"role": "assistant", "content": ask.content}  # thinking goes back untouched
    assert second["messages"][2]["content"] == [
        {"type": "tool_result", "tool_use_id": "t1", "content": "Ten good hooks"}]


def test_claude_must_write_after_a_few_reads(fake_api, guides):
    sent, box = fake_api
    box["next"] = [reading() for _ in range(llm.MAX_ROUNDS)]
    assert llm.complete("p", "s", task="script") == "{\"a\": 1}"
    calls = requests(sent)
    assert len(calls) == llm.MAX_ROUNDS + 1
    assert [c.get("tool_choice") for c in calls] == [None] * llm.MAX_ROUNDS + [{"type": "none"}]


def test_a_call_goes_without_skills_when_they_are_in_the_way(fake_api, guides):
    import httpx
    sent, box = fake_api
    too_long = httpx.Response(413, request=httpx.Request("POST", "https://api.anthropic.com/v1/messages"))
    for trouble in (message("", stop="refusal"), message("Salut, je", stop="max_tokens"),
                    anthropic.APIStatusError("too long", response=too_long, body=None)):
        sent.clear()
        box["next"] = [trouble]
        assert llm.complete("p", "s", task="script") == "{\"a\": 1}"
        assert requests(sent)[-1]["system"] == "s" and "tools" not in requests(sent)[-1]
    box["next"] = [anthropic.APIConnectionError(request=too_long.request)]  # nothing to do with skills
    with pytest.raises(llm.LLMError, match="Could not reach"):
        llm.complete("p", "s", task="script")


def test_the_second_try_for_json_goes_without_skills(fake_api, guides):
    sent, box = fake_api
    box["next"] = [message("Here is my plan, as the guide says.")]
    assert llm.ask_json("p", "s", task="script") == {"a": 1}
    assert [type(r["system"]) for r in requests(sent)] == [list, str]


def test_a_call_without_a_task_has_no_skills(fake_api, guides):
    sent, _ = fake_api
    llm.complete("p", "s")
    assert guides == [] and requests(sent)[0]["system"] == "s"


def test_old_settings_file_with_the_removed_provider_key_still_loads():
    settings.path().write_text('{"LLM_PROVIDER": "claude_cli", "LLM_MODEL": "sonnet"}', encoding="utf-8")
    assert settings.load() == {"LLM_MODEL": "sonnet"}
    assert llm.model_for() == "claude-sonnet-5-5"
