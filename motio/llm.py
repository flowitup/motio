"""LLM adapter: every call goes to the Anthropic API (Messages API, `ANTHROPIC_API_KEY` in Settings or .env).

Two tiers, both set in Settings: `LLM_MODEL` (scripts, translations, scene writing; default Claude Opus 5.5) and
`LLM_MODEL_FAST` (scoring and picking, many small calls; default Claude Haiku 5.5). Each call is recorded in the
`usage` table with its token cost (`usage.record_llm`), so Stats shows what Claude costs next to the voice.
Short names (`sonnet`, `opus`, `haiku`) from older settings still work.
A writing call names its `task` (a key of `skills.TASKS`) and gets the skills of this machine that help with it.
"""
import json
import re

from . import config
from .i18n import tr

MAIN_MODEL = "claude-opus-5-5"
FAST_MODEL = "claude-haiku-5-5"
ALIASES = {"opus": "claude-opus-5-5", "sonnet": "claude-sonnet-5-5", "haiku": "claude-haiku-5-5"}
EFFORTS = ("low", "medium", "high", "xhigh", "max")
# Models that take `output_config.effort`; older ones (Haiku 4.5, Sonnet 4.5, ...) answer 400 to it.
_EFFORT_MODELS = re.compile(r"^claude-(?:(?:opus|sonnet|haiku|fable|mythos)-5|opus-4-[5-8]|sonnet-4-6)")
MAX_TOKENS = 16000  # thinking is on by default on the 5.x models and counts inside this budget
MAX_ROUNDS = 4  # times one call may stop to read files of its skills; after the last one Claude must write


class LLMError(RuntimeError):
    pass


class BadRequest(LLMError):
    """The API refused the request itself (not valid, or too large)."""


def model_for(light: bool = False, model: str | None = None) -> str:
    name = (model or config.env("LLM_MODEL_FAST" if light else "LLM_MODEL", "") or "").strip()
    if not name:
        return FAST_MODEL if light else MAIN_MODEL
    return ALIASES.get(name.lower(), name)


def complete(prompt: str, system: str, model: str | None = None, max_tokens: int = MAX_TOKENS,
             effort: str | None = None, light: bool = False, task: str | None = None) -> str:
    import anthropic

    key = (config.env("ANTHROPIC_API_KEY") or "").strip()
    if not key:
        raise LLMError(tr("No Anthropic API key: add ANTHROPIC_API_KEY in Settings"))
    model_id = model_for(light, model)
    args: dict = {"model": model_id, "max_tokens": max_tokens, "system": system,
                  "messages": [{"role": "user", "content": prompt}]}
    if effort in EFFORTS and _EFFORT_MODELS.match(model_id):
        args["output_config"] = {"effort": effort}
    client = anthropic.Anthropic(api_key=key, max_retries=4, timeout=240.0)  # a hung call must not block the queue
    msg = _with_skills(client, args, task) if task else None
    if msg is None:
        msg = _send(client, args)
    if msg.stop_reason == "refusal":
        raise LLMError(tr("Claude declined this request: change the topic or the source and try again"))
    text = "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")
    if msg.stop_reason == "max_tokens":  # a cut answer is not valid JSON; asking again cuts it again
        raise LLMError(tr("Claude ran out of tokens before answering"))
    return text


def _with_skills(client, args: dict, task: str):
    """The answer written with the skills that help this task, after Claude has read the files it wants from them. None
    when none helps, or when they are in the way (Claude declines or runs out of tokens, the API refuses the longer
    request): the call then goes without skills."""
    from . import skills  # imported here: skills -> llm

    guides = skills.for_call(task, args["messages"][0]["content"])
    if not guides:
        return None
    args = guides.extend(args)
    try:
        msg = _send(client, args)
        for left in reversed(range(MAX_ROUNDS)):
            if msg.stop_reason != "tool_use":
                break
            args["messages"] = [*args["messages"], {"role": "assistant", "content": msg.content},
                                guides.answer(msg.content)]
            if not left:
                args["tool_choice"] = {"type": "none"}
            msg = _send(client, args)
    except BadRequest:
        return None
    return None if msg.stop_reason in ("refusal", "max_tokens") else msg


def _send(client, args: dict):
    """One request, recorded in `usage`. LLMError in the UI language when the API refuses it."""
    import anthropic

    model_id = args["model"]
    try:
        with client.messages.stream(**args) as stream:  # streaming: a long answer never hits the request timeout
            msg = stream.get_final_message()
    except anthropic.AuthenticationError as e:
        raise LLMError(tr("The Anthropic API key was refused: check ANTHROPIC_API_KEY in Settings")) from e
    except anthropic.PermissionDeniedError as e:
        raise LLMError(tr("The Anthropic API key cannot use {model}", model=model_id)) from e
    except anthropic.NotFoundError as e:
        raise LLMError(tr("Unknown Claude model: {model}", model=model_id)) from e
    except anthropic.RateLimitError as e:
        raise LLMError(tr("Anthropic API rate limit reached: try again in a minute")) from e
    except anthropic.APIConnectionError as e:
        raise LLMError(tr("Could not reach the Anthropic API: check the internet connection")) from e
    except anthropic.APIStatusError as e:
        kind = BadRequest if e.status_code in (400, 413) else LLMError
        raise kind(tr("Anthropic API error {code}: {error}", code=e.status_code, error=e.message)) from e
    _record(model_id, msg)
    return msg


def _record(model: str, msg) -> None:
    from . import usage  # imported here: usage -> channels -> topic -> llm

    u = getattr(msg, "usage", None)
    if u is not None:
        usage.record_llm(model, u.input_tokens or 0, u.output_tokens or 0,
                         getattr(u, "cache_creation_input_tokens", 0) or 0,
                         getattr(u, "cache_read_input_tokens", 0) or 0)


def parse_json(text: str):
    """Lấy JSON đầu tiên trong câu trả lời (chịu được ```json … ``` và lời dẫn)."""
    m = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if m:
        text = m.group(1)
    starts = [i for i in (text.find("{"), text.find("[")) if i >= 0]
    if not starts:
        raise LLMError(tr("No JSON found in the reply: {text}", text=text[:300]))
    # raw_decode stops at the end of the first JSON value, so a closing brace in the words after it is harmless
    value, _ = json.JSONDecoder().raw_decode(text[min(starts):])
    return value


def ask_json(prompt: str, system: str, model: str | None = None, retries: int = 1, effort: str | None = None,
             light: bool = False, task: str | None = None):
    last = None
    for n in range(retries + 1):  # asked again, the call goes without skills: they may be what led Claude astray
        out = complete(prompt, system, model, effort=effort, light=light, task=None if n else task)
        try:
            return parse_json(out)
        except (json.JSONDecodeError, LLMError) as e:
            last = e
            prompt += "\n\nRAPPEL : réponds uniquement avec du JSON valide, sans texte autour."
    raise LLMError(tr("Invalid JSON after {n} attempts: {error}", n=retries + 1, error=last))
