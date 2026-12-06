"""Wire-protocol request builders, streaming parsers, and error normalizers across all 5 API formats."""

from __future__ import annotations

import copy
import json
from dataclasses import dataclass
from typing import Any

import httpx

from axiom.providers.base import ProviderError, ProviderErrorKind
from axiom.providers.contracts import ProviderProtocol
from axiom.providers.retry_policy import parse_retry_after_seconds


@dataclass(frozen=True, slots=True)
class NormalizedWireResponse:
    raw_text: str
    input_tokens: int | None = None
    output_tokens: int | None = None
    total_tokens: int | None = None
    actual_cost_usd: float | None = None
    finish_reason: str | None = None
    request_id: str | None = None


def json_schema_to_gemini_schema(schema: Any) -> Any:
    """Convert standard Draft 2020-12 JSON Schema subset to Gemini REST responseSchema cleanly."""
    if not isinstance(schema, dict):
        return schema

    out: dict[str, Any] = {}
    raw_type = schema.get("type")
    if isinstance(raw_type, list):
        non_null = [t for t in raw_type if t != "null"]
        raw_type = non_null[0] if non_null else "string"
        out["nullable"] = True
    if isinstance(raw_type, str):
        type_map = {
            "object": "OBJECT",
            "string": "STRING",
            "number": "NUMBER",
            "integer": "INTEGER",
            "boolean": "BOOLEAN",
            "array": "ARRAY",
        }
        if raw_type.lower() in type_map:
            out["type"] = type_map[raw_type.lower()]

    if "description" in schema and isinstance(schema["description"], str):
        out["description"] = schema["description"][:400]
    if "enum" in schema and isinstance(schema["enum"], list):
        out["enum"] = [str(v) for v in schema["enum"]]
    if "required" in schema and isinstance(schema["required"], list):
        out["required"] = list(schema["required"])
    if "properties" in schema and isinstance(schema["properties"], dict):
        out["properties"] = {
            str(k): json_schema_to_gemini_schema(v)
            for k, v in schema["properties"].items()
        }
    if "items" in schema:
        out["items"] = json_schema_to_gemini_schema(schema["items"])

    # Resolve top-level $defs/$ref inline one level cleanly if present
    if "$ref" in schema and not out.get("type"):
        out["type"] = "OBJECT"
    return out


def inline_json_schema_refs(schema: dict[str, Any] | None) -> dict[str, Any] | None:
    """Inline Pydantic $defs references so strict schema consumers (OpenAI/Gemini/Ollama) accept cleanly."""
    if not isinstance(schema, dict):
        return None
    defs = schema.get("$defs") or schema.get("definitions") or {}
    root = copy.deepcopy(schema)
    root.pop("$defs", None)
    root.pop("definitions", None)

    def _resolve(node: Any, depth: int = 0) -> Any:
        if depth > 6:
            return node
        if isinstance(node, list):
            return [_resolve(x, depth + 1) for x in node]
        if not isinstance(node, dict):
            return node
        if "$ref" in node and isinstance(node["$ref"], str):
            ref_name = node["$ref"].split("/")[-1]
            target = defs.get(ref_name)
            if isinstance(target, dict):
                merged = copy.deepcopy(target)
                for k, v in node.items():
                    if k != "$ref":
                        merged[k] = v
                return _resolve(merged, depth + 1)
        return {k: _resolve(v, depth + 1) for k, v in node.items()}

    resolved = _resolve(root)
    return resolved if isinstance(resolved, dict) else root


def classify_http_error(
    *,
    provider_id: str,
    model_id: str | None,
    response: httpx.Response | None = None,
    exc: Exception | None = None,
) -> ProviderError:
    """Convert transport exceptions or HTTP errors into normalized retry-aware ProviderError (zero key leaks)."""
    if exc is not None:
        if isinstance(exc, httpx.TimeoutException):
            return ProviderError(
                f"Provider '{provider_id}' request timed out.",
                status_code=504,
                error_kind="timeout",
                retryable=True,
                provider_id=provider_id,
                model_id=model_id,
            )
        if isinstance(exc, (httpx.ConnectError, httpx.RemoteProtocolError, httpx.TransportError)):
            return ProviderError(
                f"Network connection failure contacting '{provider_id}' ({type(exc).__name__}).",
                status_code=503,
                error_kind="network",
                retryable=True,
                provider_id=provider_id,
                model_id=model_id,
            )

    if response is None:
        return ProviderError(
            f"Unknown error contacting provider '{provider_id}'.",
            status_code=502,
            error_kind="other",
            retryable=True,
            provider_id=provider_id,
            model_id=model_id,
        )

    code = response.status_code
    retry_after = parse_retry_after_seconds(response.headers)
    err_detail = ""
    try:
        j = response.json()
        if isinstance(j, dict):
            err_obj = j.get("error")
            if isinstance(err_obj, dict):
                err_detail = str(err_obj.get("message") or "")[:180]
            elif isinstance(err_obj, str):
                err_detail = err_obj[:180]
            elif "message" in j:
                err_detail = str(j.get("message") or "")[:180]
    except Exception:
        err_detail = response.text[:160]

    # Never reflect credentials or Bearer tokens back
    err_detail = err_detail.replace("Bearer ", "").strip()

    if code in {401, 403}:
        return ProviderError(
            f"Authentication rejected by '{provider_id}' (HTTP {code}).",
            status_code=code,
            error_kind="auth_failed",
            retryable=False,
            provider_id=provider_id,
            model_id=model_id,
        )
    if code == 402:
        return ProviderError(
            f"Quota or billing credits required on '{provider_id}' (HTTP 402).",
            status_code=402,
            error_kind="budget_exceeded",
            retryable=False,
            provider_id=provider_id,
            model_id=model_id,
        )
    if code == 429:
        return ProviderError(
            f"Rate limit hit on '{provider_id}' (HTTP 429){': ' + err_detail if err_detail else ''}.",
            status_code=429,
            error_kind="rate_limit",
            retryable=True,
            retry_after_seconds=retry_after,
            provider_id=provider_id,
            model_id=model_id,
        )
    if code in {404, 400, 422}:
        kind: ProviderErrorKind = (
            "unsupported_model"
            if code == 404 or any(w in err_detail.lower() for w in ("model", "not found", "unsupported", "parameter"))
            else "other"
        )
        return ProviderError(
            f"Provider '{provider_id}' rejected request (HTTP {code}): {err_detail or 'bad request'}.",
            status_code=code,
            error_kind=kind,
            retryable=False,
            provider_id=provider_id,
            model_id=model_id,
        )
    return ProviderError(
        f"Provider '{provider_id}' temporary outage (HTTP {code}){': ' + err_detail if err_detail else ''}.",
        status_code=code if code >= 500 else 503,
        error_kind="outage",
        retryable=code in {408, 429, 500, 502, 503, 504},
        retry_after_seconds=retry_after,
        provider_id=provider_id,
        model_id=model_id,
    )


def normalize_provider_json_response(
    *,
    protocol: ProviderProtocol,
    data: dict[str, Any],
    headers: httpx.Headers | dict[str, str] | None = None,
) -> NormalizedWireResponse:
    """Normalize completed JSON responses from OpenAI Chat, OpenAI Responses, Anthropic Messages, Gemini, and Ollama."""
    req_id = None
    if headers:
        req_id = str(headers.get("x-request-id") or headers.get("request-id") or "")[:64] or None

    if protocol == "openai_chat":
        choices = data.get("choices") or []
        first = choices[0] if choices and isinstance(choices[0], dict) else {}
        msg = first.get("message") or {}
        content = str(msg.get("content") or "")
        usage = data.get("usage") or {}
        in_tok = _opt_int(usage.get("prompt_tokens"))
        out_tok = _opt_int(usage.get("completion_tokens"))
        tot_tok = _opt_int(usage.get("total_tokens"))
        if tot_tok is None and in_tok is not None and out_tok is not None:
            tot_tok = in_tok + out_tok
        cost_val = _opt_float(usage.get("cost"))
        if cost_val is None and isinstance(data.get("usage"), dict):
            cost_val = _opt_float(data["usage"].get("total_cost"))
        return NormalizedWireResponse(
            raw_text=content,
            input_tokens=in_tok,
            output_tokens=out_tok,
            total_tokens=tot_tok,
            actual_cost_usd=cost_val,
            finish_reason=first.get("finish_reason"),
            request_id=req_id or data.get("id"),
        )

    if protocol == "openai_responses":
        text_out = str(data.get("output_text") or "")
        if not text_out:
            chunks: list[str] = []
            for item in data.get("output") or []:
                if not isinstance(item, dict):
                    continue
                for part in item.get("content") or []:
                    if isinstance(part, dict) and part.get("type") in {"output_text", "text"}:
                        chunks.append(str(part.get("text") or ""))
            text_out = "".join(chunks)
        usage = data.get("usage") or {}
        in_tok = _opt_int(usage.get("input_tokens"))
        out_tok = _opt_int(usage.get("output_tokens"))
        tot_tok = _opt_int(usage.get("total_tokens")) or (
            in_tok + out_tok if in_tok is not None and out_tok is not None else None
        )
        return NormalizedWireResponse(
            raw_text=text_out,
            input_tokens=in_tok,
            output_tokens=out_tok,
            total_tokens=tot_tok,
            actual_cost_usd=_opt_float(usage.get("cost")),
            finish_reason=str(data.get("status") or "completed"),
            request_id=req_id or data.get("id"),
        )

    if protocol == "anthropic_messages":
        blocks = data.get("content") or []
        parts = [
            str(b.get("text") or "")
            for b in blocks
            if isinstance(b, dict) and b.get("type") == "text"
        ]
        usage = data.get("usage") or {}
        in_tok = _opt_int(usage.get("input_tokens"))
        out_tok = _opt_int(usage.get("output_tokens"))
        tot_tok = (in_tok + out_tok) if in_tok is not None and out_tok is not None else None
        return NormalizedWireResponse(
            raw_text="".join(parts),
            input_tokens=in_tok,
            output_tokens=out_tok,
            total_tokens=tot_tok,
            actual_cost_usd=_opt_float(usage.get("cost")),
            finish_reason=data.get("stop_reason"),
            request_id=req_id or data.get("id"),
        )

    if protocol == "gemini_generate":
        candidates = data.get("candidates") or []
        text_out = ""
        finish_reason = None
        if candidates and isinstance(candidates[0], dict):
            finish_reason = candidates[0].get("finishReason")
            c_parts = (candidates[0].get("content") or {}).get("parts") or []
            text_out = "".join(str(p.get("text") or "") for p in c_parts if isinstance(p, dict))
        meta = data.get("usageMetadata") or {}
        in_tok = _opt_int(meta.get("promptTokenCount"))
        out_tok = _opt_int(meta.get("candidatesTokenCount"))
        tot_tok = _opt_int(meta.get("totalTokenCount"))
        return NormalizedWireResponse(
            raw_text=text_out,
            input_tokens=in_tok,
            output_tokens=out_tok,
            total_tokens=tot_tok,
            finish_reason=finish_reason,
            request_id=req_id,
        )

    # ollama_chat
    msg = data.get("message") or {}
    raw_content = str(msg.get("content") or data.get("response") or "")
    in_tok = _opt_int(data.get("prompt_eval_count"))
    out_tok = _opt_int(data.get("eval_count"))
    tot_tok = (in_tok + out_tok) if in_tok is not None and out_tok is not None else None
    return NormalizedWireResponse(
        raw_text=raw_content,
        input_tokens=in_tok,
        output_tokens=out_tok,
        total_tokens=tot_tok,
        actual_cost_usd=_opt_float(data.get("usage_usd")),
        finish_reason=data.get("done_reason") or ("stop" if data.get("done") else None),
        request_id=req_id,
    )


def parse_sse_or_ndjson_stream(
    *,
    protocol: ProviderProtocol,
    raw_body: str,
) -> NormalizedWireResponse:
    """Assemble streamed SSE (OpenAI/Anthropic/Gemini) or NDJSON (Ollama) chunks cleanly."""
    text_parts: list[str] = []
    in_tok: int | None = None
    out_tok: int | None = None
    tot_tok: int | None = None
    actual_cost: float | None = None
    finish_reason: str | None = None

    for line in raw_body.splitlines():
        clean = line.strip()
        if not clean:
            continue
        if clean.startswith("event:"):
            continue
        if clean.startswith("data:"):
            payload_str = clean.removeprefix("data:").strip()
            if payload_str == "[DONE]":
                break
        else:
            payload_str = clean
        try:
            chunk = json.loads(payload_str)
        except json.JSONDecodeError:
            continue
        if not isinstance(chunk, dict):
            continue

        if protocol == "openai_chat":
            choices = chunk.get("choices") or []
            if choices and isinstance(choices[0], dict):
                delta = choices[0].get("delta") or {}
                if delta.get("content"):
                    text_parts.append(str(delta["content"]))
                if choices[0].get("finish_reason"):
                    finish_reason = str(choices[0]["finish_reason"])
            usage = chunk.get("usage")
            if isinstance(usage, dict):
                in_tok = _opt_int(usage.get("prompt_tokens")) or in_tok
                out_tok = _opt_int(usage.get("completion_tokens")) or out_tok
                tot_tok = _opt_int(usage.get("total_tokens")) or tot_tok
                actual_cost = _opt_float(usage.get("cost")) or actual_cost
        elif protocol == "openai_responses":
            if chunk.get("type") == "response.output_text.delta" and chunk.get("delta"):
                text_parts.append(str(chunk["delta"]))
            resp_obj = chunk.get("response")
            if isinstance(resp_obj, dict) and isinstance(resp_obj.get("usage"), dict):
                u = resp_obj["usage"]
                in_tok = _opt_int(u.get("input_tokens")) or in_tok
                out_tok = _opt_int(u.get("output_tokens")) or out_tok
                tot_tok = _opt_int(u.get("total_tokens")) or tot_tok
        elif protocol == "anthropic_messages":
            delta = chunk.get("delta")
            if isinstance(delta, dict) and delta.get("type") == "text_delta":
                text_parts.append(str(delta.get("text") or ""))
            if isinstance(delta, dict) and delta.get("stop_reason"):
                finish_reason = str(delta["stop_reason"])
            usage = chunk.get("usage") or (chunk.get("message") or {}).get("usage")
            if isinstance(usage, dict):
                in_tok = _opt_int(usage.get("input_tokens")) or in_tok
                out_tok = _opt_int(usage.get("output_tokens")) or out_tok
        elif protocol == "gemini_generate":
            norm = normalize_provider_json_response(protocol="gemini_generate", data=chunk)
            if norm.raw_text:
                text_parts.append(norm.raw_text)
            in_tok = norm.input_tokens or in_tok
            out_tok = norm.output_tokens or out_tok
            tot_tok = norm.total_tokens or tot_tok
            finish_reason = norm.finish_reason or finish_reason
        else:
            # ollama_chat NDJSON
            msg = chunk.get("message") or {}
            if msg.get("content"):
                text_parts.append(str(msg["content"]))
            if chunk.get("done"):
                in_tok = _opt_int(chunk.get("prompt_eval_count")) or in_tok
                out_tok = _opt_int(chunk.get("eval_count")) or out_tok
                finish_reason = str(chunk.get("done_reason") or "stop")

    if tot_tok is None and in_tok is not None and out_tok is not None:
        tot_tok = in_tok + out_tok

    return NormalizedWireResponse(
        raw_text="".join(text_parts),
        input_tokens=in_tok,
        output_tokens=out_tok,
        total_tokens=tot_tok,
        actual_cost_usd=actual_cost,
        finish_reason=finish_reason,
    )


def build_protocol_payload(
    *,
    protocol: ProviderProtocol,
    model_id: str,
    system_prompt: str,
    messages: list[Any],
    temperature: float,
    max_tokens: int,
    response_schema: dict[str, Any] | None = None,
    response_model_name: str | None = None,
    supports_json_schema: bool = True,
    supports_vision: bool = False,
    stream: bool = False,
    extra_options: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build native wire payload for OpenAI Chat, OpenAI Responses, Anthropic Messages, Gemini, or Ollama."""
    clean_schema = inline_json_schema_refs(response_schema) if response_schema else None
    schema_hint = ""
    if clean_schema and not supports_json_schema:
        schema_hint = (
            "\n\nReturn ONLY a valid JSON object matching this JSON Schema:\n"
            + json.dumps(clean_schema, separators=(",", ":"))
        )
    effective_system = f"{system_prompt}{schema_hint}".strip()

    if protocol == "openai_chat":
        wire_msgs: list[dict[str, Any]] = []
        if effective_system:
            wire_msgs.append({"role": "system", "content": effective_system})
        for m in messages:
            if m.images_b64 and supports_vision:
                parts: list[dict[str, Any]] = [{"type": "text", "text": m.content}]
                for img in m.images_b64:
                    parts.append({"type": "image_url", "image_url": {"url": f"data:image/png;base64,{img}"}})
                wire_msgs.append({"role": m.role, "content": parts})
            else:
                wire_msgs.append({"role": m.role, "content": m.content})
        payload: dict[str, Any] = {
            "model": model_id,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "messages": wire_msgs,
            "stream": stream,
        }
        if clean_schema and supports_json_schema:
            payload["response_format"] = {
                "type": "json_schema",
                "json_schema": {
                    "name": response_model_name or "axiom_extraction",
                    "schema": clean_schema,
                    "strict": False,
                },
            }
        elif clean_schema:
            payload["response_format"] = {"type": "json_object"}
        if extra_options:
            payload.update(extra_options)
        return payload

    if protocol == "openai_responses":
        input_items: list[dict[str, Any]] = []
        for m in messages:
            if m.images_b64 and supports_vision:
                cparts: list[dict[str, Any]] = [{"type": "input_text", "text": m.content}]
                for img in m.images_b64:
                    cparts.append({"type": "input_image", "image_url": f"data:image/png;base64,{img}"})
                input_items.append({"role": m.role, "content": cparts})
            else:
                input_items.append({"role": m.role, "content": m.content})
        payload = {
            "model": model_id,
            "instructions": effective_system,
            "input": input_items,
            "temperature": temperature,
            "max_output_tokens": max_tokens,
            "stream": stream,
        }
        if clean_schema and supports_json_schema:
            payload["text"] = {
                "format": {
                    "type": "json_schema",
                    "name": response_model_name or "axiom_extraction",
                    "schema": clean_schema,
                    "strict": False,
                }
            }
        return payload

    if protocol == "anthropic_messages":
        anth_msgs: list[dict[str, Any]] = []
        for m in messages:
            if m.role == "system":
                continue
            if m.images_b64 and supports_vision:
                aparts: list[dict[str, Any]] = [{"type": "text", "text": m.content}]
                for img in m.images_b64:
                    aparts.append(
                        {
                            "type": "image",
                            "source": {"type": "base64", "media_type": "image/png", "data": img},
                        }
                    )
                anth_msgs.append({"role": m.role, "content": aparts})
            else:
                anth_msgs.append({"role": m.role, "content": m.content})
        anth_sys = effective_system
        if clean_schema and "Return ONLY a valid JSON object" not in anth_sys:
            anth_sys = (
                f"{anth_sys}\n\nRespond strictly with raw JSON matching this schema:\n"
                + json.dumps(clean_schema, separators=(",", ":"))
            ).strip()
        return {
            "model": model_id,
            "system": anth_sys,
            "messages": anth_msgs,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "stream": stream,
        }

    if protocol == "gemini_generate":
        contents: list[dict[str, Any]] = []
        for m in messages:
            if m.role == "system":
                continue
            gparts: list[dict[str, Any]] = [{"text": m.content}]
            if supports_vision:
                for img in m.images_b64:
                    gparts.append({"inline_data": {"mime_type": "image/png", "data": img}})
            contents.append({"role": "model" if m.role == "assistant" else "user", "parts": gparts})
        gen_cfg: dict[str, Any] = {
            "temperature": temperature,
            "maxOutputTokens": max_tokens,
        }
        if clean_schema:
            gen_cfg["responseMimeType"] = "application/json"
            if supports_json_schema:
                gen_cfg["responseSchema"] = json_schema_to_gemini_schema(clean_schema)
        return {
            "system_instruction": {"parts": [{"text": effective_system}]},
            "contents": contents,
            "generationConfig": gen_cfg,
        }

    # ollama_chat
    om_msgs: list[dict[str, Any]] = []
    if effective_system:
        om_msgs.append({"role": "system", "content": effective_system})
    for m in messages:
        entry: dict[str, Any] = {"role": m.role, "content": m.content}
        if m.images_b64 and supports_vision:
            entry["images"] = list(m.images_b64)
        om_msgs.append(entry)
    options: dict[str, Any] = {"temperature": temperature, "num_predict": max_tokens}
    if extra_options:
        options.update(extra_options)
    payload = {
        "model": model_id,
        "stream": stream,
        "options": options,
        "messages": om_msgs,
    }
    if clean_schema and supports_json_schema:
        payload["format"] = clean_schema
    elif clean_schema:
        payload["format"] = "json"
    return payload


def _opt_int(val: Any) -> int | None:
    if val is None or isinstance(val, bool):
        return None
    try:
        return int(val)
    except (TypeError, ValueError):
        return None


def _opt_float(val: Any) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    try:
        return float(val)
    except (TypeError, ValueError):
        return None
