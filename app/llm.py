"""The language-model layer: one interface, several providers.

The rest of the app never talks to a provider directly. It creates a
Conversation and uses three methods:
    add_user(text)            - what the retailer said
    add_tool_results(results) - what our tools returned
    generate()                - the model's reply: text and/or tool calls

The implementation:
  * OpenAIStyleConversation  - any provider speaking the common "OpenAI-style"
                               chat format: Gemini (free tier), Groq, Ollama (local)

Each conversation keeps its history in its provider's own format and sends
every reply back exactly as received (some providers attach hidden data, such
as Gemini's thought signatures, that must be returned unchanged).

Check your setup (lists models, sends one tiny request):
    .venv/bin/python -m app.llm
"""
import json
import os
import re
import time
from dataclasses import dataclass, field

from app import config


OPENAI_STYLE_PROVIDERS = {
    # provider: (base URL, environment variable holding the API key)
    "gemini": ("https://generativelanguage.googleapis.com/v1beta/openai/", "GEMINI_API_KEY"),
    "groq": ("https://api.groq.com/openai/v1", "GROQ_API_KEY"),
    "ollama": ("http://localhost:11434/v1", None),
    # Sarvam AI (Indian-language models). SARVAM_BASE_URL can switch to the v2 (beta) endpoint.
    "sarvam": (os.environ.get("SARVAM_BASE_URL", "https://api.sarvam.ai/v1"), "SARVAM_API_KEY"),
}


class LLMSetupError(RuntimeError):
    """Missing key, unknown provider, etc. - a problem the user can fix."""


@dataclass
class ToolCall:
    id: str
    name: str
    args: dict | None          # None if the model sent arguments that aren't valid JSON
    raw_args: str = ""


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    cached_tokens: int = 0


@dataclass
class LLMReply:
    text: str
    tool_calls: list[ToolCall] = field(default_factory=list)
    refused: bool = False
    usage: Usage = field(default_factory=Usage)


# ---------- OpenAI-style providers (Gemini, Groq, Ollama) ----------

def _strip_schema(schema):
    """Drop schema keywords some providers reject. Our own code validates arguments anyway."""
    if isinstance(schema, dict):
        return {k: _strip_schema(v) for k, v in schema.items() if k not in ("additionalProperties", "strict")}
    if isinstance(schema, list):
        return [_strip_schema(v) for v in schema]
    return schema


def to_openai_tools(tools: list) -> list:
    return [{"type": "function", "function": {"name": t["name"], "description": t["description"],
                                              "parameters": _strip_schema(t["input_schema"])}} for t in tools]


class OpenAIStyleConversation:
    def __init__(self, system_blocks: list[str], tools: list | None, model: str, provider: str, client=None):
        if client is None:
            if provider not in OPENAI_STYLE_PROVIDERS:
                raise LLMSetupError(f"Unknown LLM_PROVIDER '{provider}'")
            from openai import OpenAI
            base_url, key_var = OPENAI_STYLE_PROVIDERS[provider]
            key = os.environ.get(key_var) if key_var else "ollama"
            if not key:
                raise LLMSetupError(f"{key_var} is not set. Put it in the project's .env file.")
            # The SDK retries brief server errors; per-minute rate limits are handled in _call_with_wait.
            # Sarvam's own key header is sent too, alongside the standard Bearer token.
            headers = {"api-subscription-key": key} if provider == "sarvam" else None
            client = OpenAI(base_url=base_url, api_key=key, max_retries=3, timeout=120, default_headers=headers)
        self.client, self.model, self.provider = client, model, provider
        self.tools = to_openai_tools(tools) if tools else None
        self.messages: list[dict] = []
        if system_blocks:
            self.messages.append({"role": "system", "content": "\n\n".join(system_blocks)})

    def add_user(self, text: str):
        self.messages.append({"role": "user", "content": text})

    def add_assistant_text(self, text: str):
        self.messages.append({"role": "assistant", "content": text})

    def add_note(self, text: str):
        """An instruction from our code (not from the retailer)."""
        self.messages.append({"role": "user", "content": f"[System instruction, not the retailer: {text}]"})

    def add_tool_results(self, results: list[tuple[str, dict]]):
        for call_id, r in results:
            self.messages.append({"role": "tool", "tool_call_id": call_id, "content": json.dumps(r, ensure_ascii=False)})

    def generate(self, json_schema: dict | None = None) -> LLMReply:
        messages = self.messages
        kwargs = {}
        if self.tools:
            kwargs.update(tools=self.tools, tool_choice="auto")
        if json_schema:
            kwargs["response_format"] = {"type": "json_object"}
            messages = messages + [{"role": "system", "content": "Reply with only a JSON object matching this "
                                                                 f"schema:\n{json.dumps(json_schema)}"}]
        if config.LLM_REASONING_EFFORT:
            kwargs["reasoning_effort"] = config.LLM_REASONING_EFFORT
        response = _call_with_wait(self.client.chat.completions.create, model=self.model, messages=messages, **kwargs)
        choice = response.choices[0]
        msg = choice.message
        # Send the reply back exactly as received (keeps hidden fields like thought signatures).
        echoed = msg.model_dump(exclude_none=True)
        echoed.setdefault("content", msg.content or "")
        calls = []
        for i, tc in enumerate(msg.tool_calls or []):
            call_id = tc.id or f"call_{len(self.messages)}_{i}"
            if not tc.id:
                echoed["tool_calls"][i]["id"] = call_id
            try:
                args = json.loads(tc.function.arguments or "{}")
                args = args if isinstance(args, dict) else None
            except json.JSONDecodeError:
                args = None
            calls.append(ToolCall(call_id, tc.function.name, args, tc.function.arguments or ""))
        self.messages.append(echoed)
        u = response.usage
        usage = Usage(getattr(u, "prompt_tokens", 0) or 0, getattr(u, "completion_tokens", 0) or 0) if u else Usage()
        refused = choice.finish_reason == "content_filter" and not calls and not msg.content
        # Some reasoning models put their private thinking inside the text; the retailer must never hear it.
        spoken = re.sub(r"<think>.*?(</think>|$)", "", msg.content or "", flags=re.S).strip()
        return LLMReply(text=spoken, tool_calls=calls, refused=refused, usage=usage)


def _call_with_wait(create, attempts: int = 6, **kwargs):
    """Call the API; on a per-minute rate limit, wait as long as the provider asks and try again.

    A daily limit can't be waited out within a call, so it is raised straight away.
    """
    for attempt in range(attempts):
        try:
            return create(**kwargs)
        except Exception as e:  # noqa: BLE001
            if type(e).__name__ != "RateLimitError" or attempt == attempts - 1:
                raise
            body = json.dumps(getattr(e, "body", None) or str(e))
            if "PerDay" in body:
                raise
            match = re.search(r'retryDelay\W+(\d+)', body)
            time.sleep(min(int(match.group(1)) + 1 if match else 15 * (attempt + 1), 70))


# ---------- factory ----------

def new_conversation(system_blocks: list[str], tools: list | None = None, role: str = "agent",
                     provider: str | None = None, client=None):
    """A Conversation for the configured provider. role: agent | sim | judge."""
    provider = provider or config.LLM_PROVIDER
    model = {"agent": config.LLM_MODEL, "sim": config.SIM_MODEL, "judge": config.JUDGE_MODEL}[role]
    return OpenAIStyleConversation(system_blocks, tools, model=model, provider=provider, client=client)


def friendly_error(e: Exception) -> str | None:
    """A plain-English message for setup problems, or None if it's a real bug."""
    name = type(e).__name__
    if isinstance(e, LLMSetupError):
        return str(e)
    if name == "AuthenticationError" or name == "PermissionDeniedError":
        return f"The {config.LLM_PROVIDER} API key was rejected. Check the key in your .env file."
    if name == "NotFoundError":
        return f"Model '{config.LLM_MODEL}' not found at {config.LLM_PROVIDER}. Run `python -m app.llm` to list models."
    if name == "RateLimitError":
        return f"{config.LLM_PROVIDER} rate limit reached (free-tier limits). Wait a bit and try again."
    if name == "APIConnectionError":
        return f"Could not reach the {config.LLM_PROVIDER} API. Check your internet connection."
    return None


def main():
    """Setup check: show settings, list models, send one tiny request."""
    print(f"Provider: {config.LLM_PROVIDER}   model: {config.LLM_MODEL}")
    try:
        if config.LLM_PROVIDER in OPENAI_STYLE_PROVIDERS:
            conv = new_conversation([])
            try:
                ids = sorted(m.id for m in conv.client.models.list())
                print(f"Models available to your key ({len(ids)}):")
                for i in ids:
                    print(f"   {i}")
            except Exception:  # noqa: BLE001 - not every provider lists its models
                print("(This provider doesn't list its models; trying a request.)")
        conv = new_conversation(["Reply in at most five words."])
        conv.add_user("Say namaste in Hindi.")
        reply = conv.generate()
        print(f"Test reply: {reply.text!r}  ({reply.usage.input_tokens} in / {reply.usage.output_tokens} out tokens)")
        print("Setup OK.")
    except Exception as e:  # noqa: BLE001 - show a readable message for setup problems
        msg = friendly_error(e)
        if msg is None:
            raise
        print(f"Setup problem: {msg}")


if __name__ == "__main__":
    main()
