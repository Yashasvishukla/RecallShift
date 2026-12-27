"""Structured generation only. A request never falls back to another model or provider."""
import json
import math
import time
from email.utils import parsedate_to_datetime

import httpx

from .provider_settings import DEFAULT_OPENROUTER_MODEL, FormatterSettings, configuration_issue

BASE = {
    "openrouter": "https://openrouter.ai/api/v1",
    "groq": "https://api.groq.com/openai/v1",
    "xai": "https://api.x.ai/v1",
}

# Reasoning and the final JSON share the same completion allowance on Muse.
MUSE_BUDGETS = {
    "revision_brief": 8192,
    "design_decisions": 12288,
    "design_comparison": 8192,
    "design_evidence_review": 8192,
}


class ModelUnavailable(Exception):
    def __init__(self, *, retry, reason="response", retry_after=None):
        super().__init__(reason)
        self.retry = retry
        self.reason = reason
        self.retry_after = retry_after


def openrouter_limit(response):
    """Keep only a bounded delay, never a provider's raw error or headers."""
    try:
        metadata = response.json()["error"]["metadata"]
    except (KeyError, ValueError, TypeError):
        metadata = None
    metadata = metadata if isinstance(metadata, dict) else {}
    nested = metadata.get("headers")
    hints = {k.lower(): str(v) for k, v in nested.items()} if isinstance(nested, dict) else {}
    hints.update(response.headers)
    now = time.time()
    delays = []
    retry = hints.get("retry-after", "")
    if retry.isdecimal() and len(retry) <= 10:
        delays.append(int(retry))
    elif retry:
        try:
            date = parsedate_to_datetime(retry)
            if date.tzinfo:
                delays.append(math.ceil(date.timestamp() - now))
        except (TypeError, ValueError, OverflowError, OSError):
            pass
    reset = hints.get("x-ratelimit-reset", "")
    if reset.isdecimal() and len(reset) in (10, 13):
        # OpenRouter uses epoch milliseconds. Some upstreams use seconds.
        delays.append(math.ceil(int(reset) / (1000 if len(reset) == 13 else 1) - now))
    delay = max(delays, default=-1)
    if delay < 0 and not retry and not reset and (metadata.get("provider_name") or metadata.get("provider_code")):
        # A hosting provider throttled this model without giving a retry time.
        delay = 3
    return ModelUnavailable(retry=True, reason="rate_limit",
                            retry_after=max(1, delay) if 0 <= delay <= 86400 else None)


def http_error(response):
    status = response.status_code
    if status == 429:
        return "rate_limit"
    details = response.text[:2000].lower()
    if status == 402 or any(word in details for word in ("credit balance", "spending limit", "billing")):
        return "billing"
    if status in (401, 403) or (status == 400 and ("incorrect api key" in details or "invalid api key" in details)):
        return "credentials"
    if status == 404:
        return "model"
    return "provider" if status >= 500 else "request"


def verify_connection(config: FormatterSettings):
    if issue := configuration_issue(config):
        return issue
    base = BASE[config.provider]
    try:
        with httpx.Client(timeout=10, trust_env=False, headers={"Authorization": f"Bearer {config.secret}"}) as client:
            if config.provider == "openrouter":
                # The model catalog is public, so it cannot establish key validity.
                key = client.get(base + "/key")
                key.raise_for_status()
                if not isinstance(key.json()["data"], dict):
                    return "response"
            response = client.get(base + "/models")
            response.raise_for_status()
            for entry in response.json()["data"]:
                if entry["id"] != config.model and not (
                        config.provider == "xai" and config.model in (entry.get("aliases") or [])):
                    continue
                if not entry.get("active", True):
                    return "model"
                if config.provider == "openrouter" and not {"structured_outputs", "response_format"}.intersection(
                        entry.get("supported_parameters") or []):
                    return "schema_model"
                return None
        return "model"
    except httpx.HTTPStatusError as error:
        return http_error(error.response)
    except httpx.HTTPError:
        return "network"
    except (KeyError, TypeError, ValueError):
        return "response"


def structured_response(instructions, inputs, schema, name, config: FormatterSettings, *, timeout, max_tokens):
    if issue := configuration_issue(config):
        raise ModelUnavailable(retry=False, reason=issue)
    messages = [{"role": "system", "content": instructions},
                {"role": "user", "content": json.dumps(inputs, ensure_ascii=False)}]
    spec = {"name": name, "schema": schema.model_json_schema(), "strict": True}
    url = BASE[config.provider]
    if config.provider == "xai":
        url += "/responses"
        request = {"model": config.model, "store": False, "max_output_tokens": max_tokens,
                   "input": messages, "text": {"format": {"type": "json_schema", **spec}}}
    else:
        url += "/chat/completions"
        request = {"model": config.model, "messages": messages,
                   "response_format": {"type": "json_schema", "json_schema": spec}}
        if config.provider == "openrouter":
            request["max_tokens"] = max_tokens
            if config.model == DEFAULT_OPENROUTER_MODEL and name in MUSE_BUDGETS:
                request["reasoning"] = {"effort": "low"}
                request["max_tokens"] = max(max_tokens, MUSE_BUDGETS[name])
                timeout = max(timeout, 75)
            request["provider"] = {"require_parameters": True,
                                   "max_price": {"prompt": 0, "completion": 0, "request": 0}}
        else:
            request["max_completion_tokens"] = max_tokens
            if config.model.startswith("openai/gpt-oss-"):
                request.update(reasoning_effort="low", include_reasoning=False)
    try:
        with httpx.Client(timeout=timeout, trust_env=False) as client:
            response = client.post(url, headers={"Authorization": f"Bearer {config.secret}"}, json=request)
            response.raise_for_status()
        data = response.json()
        if data.get("error"):
            # A provider can return an upstream error inside an HTTP 200 envelope.
            code = str(data["error"].get("code")) if isinstance(data["error"], dict) else ""
            reason = {"429": "rate_limit", "402": "billing", "401": "credentials",
                      "403": "credentials", "404": "model"}.get(code, "provider")
            if reason == "rate_limit" and config.provider == "openrouter":
                raise openrouter_limit(response)
            raise ModelUnavailable(retry=reason in {"rate_limit", "provider"}, reason=reason)
        if config.provider == "xai":
            if data["status"] != "completed":
                raise ValueError
            output = "".join(part["text"] for item in data["output"] if item["type"] == "message"
                             for part in item["content"] if part["type"] == "output_text")
        else:
            choice = data["choices"][0]
            if choice.get("error") or choice.get("finish_reason") == "error":
                raise ModelUnavailable(retry=True, reason="provider")
            if choice.get("finish_reason") == "content_filter" or (choice.get("message") or {}).get("refusal"):
                raise ModelUnavailable(retry=False, reason="refused")
            if choice.get("finish_reason") == "length":
                raise ModelUnavailable(retry=True, reason="truncated")
            if choice["finish_reason"] != "stop":
                raise ModelUnavailable(retry=False)
            output = choice["message"]["content"]
        model = data["model"]
        if not isinstance(model, str) or not 0 < len(model) <= 200 or "\x00" in model:
            raise ValueError
        return model, schema.model_validate_json(output)
    except httpx.HTTPStatusError as error:
        reason = http_error(error.response)
        if reason == "rate_limit" and config.provider == "openrouter":
            raise openrouter_limit(error.response) from None
        raise ModelUnavailable(retry=reason in {"rate_limit", "provider"}, reason=reason) from None
    except httpx.HTTPError:
        raise ModelUnavailable(retry=True, reason="network") from None
    except (IndexError, KeyError, TypeError, ValueError, AttributeError):
        raise ModelUnavailable(retry=True) from None
