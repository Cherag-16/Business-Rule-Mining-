"""Concrete LLM provider adapters (Gemini, OpenAI-compatible, Anthropic, DevSimulator)."""

from __future__ import annotations

from datetime import datetime, timezone
import json
import time
from typing import Any

import httpx

from ..core.config import Settings
from ..core.security import sha256_text
from .base import (
    LLMCallRequest,
    LLMCallResult,
    LLMProvider,
    SimulationForbiddenError,
    parse_structured_rule_response,
)


def _compute_cost(
    input_tokens: int | None,
    output_tokens: int | None,
    in_price: float | None,
    out_price: float | None,
) -> float | None:
    if input_tokens is None or output_tokens is None:
        return None
    if in_price is None or out_price is None:
        return None
    return round((input_tokens / 1000.0) * in_price + (output_tokens / 1000.0) * out_price, 6)


def _classify_http_status(status_code: int) -> str:
    if status_code in (401, 403):
        return "auth_error"
    if status_code == 429:
        return "rate_limit"
    return "api_error"


class BaseHttpLLMProvider(LLMProvider):
    """Shared bounded-retry execution and provenance recorder for HTTP-backed providers."""

    def __init__(
        self,
        provider_name: str,
        model_id: str,
        api_key: str | None,
        input_price_per_1k: float | None = None,
        output_price_per_1k: float | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.provider_name = provider_name
        self.model_id = model_id
        self.api_key = (api_key or "").strip()
        self.input_price_per_1k = input_price_per_1k
        self.output_price_per_1k = output_price_per_1k
        self.transport = transport

    def _client(self, timeout_seconds: int) -> httpx.AsyncClient:
        return httpx.AsyncClient(timeout=float(timeout_seconds), transport=self.transport)

    async def _invoke_once(
        self, client: httpx.AsyncClient, req: LLMCallRequest
    ) -> tuple[str, int | None, int | None]:
        raise NotImplementedError

    async def generate_structured_rules(self, req: LLMCallRequest) -> LLMCallResult:
        raw_req_payload = json.dumps(
            {
                "provider": self.provider_name,
                "model_id": self.model_id,
                "prompt_version": req.prompt_version,
                "temperature": req.temperature,
                "system_prompt": req.system_prompt,
                "user_prompt": req.user_prompt,
            },
            sort_keys=True,
        )
        req_hash = sha256_text(raw_req_payload)
        req_ts = datetime.now(timezone.utc)
        t0 = time.perf_counter()

        if not self.api_key:
            resp_ts = datetime.now(timezone.utc)
            return LLMCallResult(
                provider=self.provider_name,
                model_id=self.model_id,
                prompt_version=req.prompt_version,
                temperature=req.temperature,
                request_timestamp=req_ts,
                response_timestamp=resp_ts,
                latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                input_tokens=None,
                output_tokens=None,
                estimated_cost_usd=None,
                raw_request_text=raw_req_payload,
                raw_response_text="",
                request_hash=req_hash,
                response_hash=sha256_text(""),
                parsed_rules=[],
                parsed_json=None,
                call_status="auth_error",
                error_detail=f"Missing API credential for provider '{self.provider_name}'.",
                is_simulated=False,
            )

        last_status = "api_error"
        last_error = "Unknown error"
        raw_resp = ""
        in_tok: int | None = None
        out_tok: int | None = None

        attempts = max(1, 1 + req.max_retries)
        for attempt in range(attempts):
            try:
                async with self._client(req.timeout_seconds) as client:
                    raw_resp, in_tok, out_tok = await self._invoke_once(client, req)
                try:
                    parsed_rules, parsed_json = parse_structured_rule_response(raw_resp)
                except ValueError as parse_exc:
                    resp_ts = datetime.now(timezone.utc)
                    return LLMCallResult(
                        provider=self.provider_name,
                        model_id=self.model_id,
                        prompt_version=req.prompt_version,
                        temperature=req.temperature,
                        request_timestamp=req_ts,
                        response_timestamp=resp_ts,
                        latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                        input_tokens=in_tok,
                        output_tokens=out_tok,
                        estimated_cost_usd=_compute_cost(
                            in_tok, out_tok, self.input_price_per_1k, self.output_price_per_1k
                        ),
                        raw_request_text=raw_req_payload,
                        raw_response_text=raw_resp,
                        request_hash=req_hash,
                        response_hash=sha256_text(raw_resp),
                        parsed_rules=[],
                        parsed_json=None,
                        call_status="malformed_output",
                        error_detail=str(parse_exc),
                        is_simulated=False,
                    )

                resp_ts = datetime.now(timezone.utc)
                return LLMCallResult(
                    provider=self.provider_name,
                    model_id=self.model_id,
                    prompt_version=req.prompt_version,
                    temperature=req.temperature,
                    request_timestamp=req_ts,
                    response_timestamp=resp_ts,
                    latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                    input_tokens=in_tok,
                    output_tokens=out_tok,
                    estimated_cost_usd=_compute_cost(
                        in_tok, out_tok, self.input_price_per_1k, self.output_price_per_1k
                    ),
                    raw_request_text=raw_req_payload,
                    raw_response_text=raw_resp,
                    request_hash=req_hash,
                    response_hash=sha256_text(raw_resp),
                    parsed_rules=parsed_rules,
                    parsed_json=parsed_json,
                    call_status="success",
                    error_detail=None,
                    is_simulated=False,
                )
            except httpx.TimeoutException as exc:
                last_status = "timeout"
                last_error = f"Request timed out after {req.timeout_seconds}s: {exc}"
            except httpx.HTTPStatusError as exc:
                last_status = _classify_http_status(exc.response.status_code)
                raw_resp = exc.response.text
                last_error = f"HTTP {exc.response.status_code}: {raw_resp[:400]}"
                if last_status == "auth_error" or (400 <= exc.response.status_code < 500 and exc.response.status_code != 429):
                    break  # Never retry deterministic client/auth errors
            except httpx.HTTPError as exc:
                last_status = "api_error"
                last_error = f"Transport error: {exc}"

            if attempt + 1 < attempts:
                import asyncio

                await asyncio.sleep(min(2.0, 0.4 * (2**attempt)))

        resp_ts = datetime.now(timezone.utc)
        return LLMCallResult(
            provider=self.provider_name,
            model_id=self.model_id,
            prompt_version=req.prompt_version,
            temperature=req.temperature,
            request_timestamp=req_ts,
            response_timestamp=resp_ts,
            latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            input_tokens=in_tok,
            output_tokens=out_tok,
            estimated_cost_usd=None,
            raw_request_text=raw_req_payload,
            raw_response_text=raw_resp,
            request_hash=req_hash,
            response_hash=sha256_text(raw_resp),
            parsed_rules=[],
            parsed_json=None,
            call_status=last_status,
            error_detail=last_error,
            is_simulated=False,
        )


class GeminiProvider(BaseHttpLLMProvider):
    """Google Gemini REST API adapter (supports live API & deterministic httpx transport tests)."""

    def __init__(
        self,
        model_id: str,
        api_key: str | None,
        input_price_per_1k: float | None = None,
        output_price_per_1k: float | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        super().__init__(
            provider_name="gemini",
            model_id=model_id,
            api_key=api_key,
            input_price_per_1k=input_price_per_1k,
            output_price_per_1k=output_price_per_1k,
            transport=transport,
        )

    async def verify_connectivity(self) -> tuple[bool, str]:
        if not self.api_key:
            return False, "GEMINI_API_KEY is not configured."
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model_id}"
        try:
            async with self._client(10) as client:
                resp = await client.get(url, headers={"x-goog-api-key": self.api_key})
                if resp.status_code == 200:
                    return True, f"Connected to Gemini model '{self.model_id}'."
                return False, f"Gemini preflight HTTP {resp.status_code}: {resp.text[:200]}"
        except Exception as exc:
            return False, f"Gemini preflight connectivity error: {exc}"

    async def _invoke_once(
        self, client: httpx.AsyncClient, req: LLMCallRequest
    ) -> tuple[str, int | None, int | None]:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model_id}:generateContent"
        body = {
            "systemInstruction": {"parts": [{"text": req.system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": req.user_prompt}]}],
            "generationConfig": {
                "temperature": req.temperature,
                "responseMimeType": "application/json",
            },
        }
        resp = await client.post(url, json=body, headers={"x-goog-api-key": self.api_key})
        resp.raise_for_status()
        payload = resp.json()
        candidates = payload.get("candidates") or []
        parts = ((candidates[0].get("content") or {}).get("parts") or []) if candidates else []
        text = "".join(p.get("text", "") for p in parts)
        usage = payload.get("usageMetadata") or {}
        in_tok = usage.get("promptTokenCount")
        out_tok = usage.get("candidatesTokenCount")
        return text, in_tok, out_tok


class OpenAIProvider(BaseHttpLLMProvider):
    """OpenAI / OpenAI-compatible Chat Completions adapter."""

    def __init__(
        self,
        model_id: str,
        api_key: str | None,
        base_url: str = "https://api.openai.com/v1",
        input_price_per_1k: float | None = None,
        output_price_per_1k: float | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        super().__init__(
            provider_name="openai",
            model_id=model_id,
            api_key=api_key,
            input_price_per_1k=input_price_per_1k,
            output_price_per_1k=output_price_per_1k,
            transport=transport,
        )
        self.base_url = base_url.rstrip("/")

    async def verify_connectivity(self) -> tuple[bool, str]:
        if not self.api_key:
            return False, "OPENAI_API_KEY is not configured."
        try:
            async with self._client(10) as client:
                resp = await client.get(
                    f"{self.base_url}/models",
                    headers={"Authorization": f"Bearer {self.api_key}"},
                )
                if resp.status_code == 200:
                    return True, f"Connected to OpenAI-compatible endpoint ({self.model_id})."
                return False, f"OpenAI preflight HTTP {resp.status_code}: {resp.text[:200]}"
        except Exception as exc:
            return False, f"OpenAI preflight connectivity error: {exc}"

    async def _invoke_once(
        self, client: httpx.AsyncClient, req: LLMCallRequest
    ) -> tuple[str, int | None, int | None]:
        body = {
            "model": self.model_id,
            "temperature": req.temperature,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": req.system_prompt},
                {"role": "user", "content": req.user_prompt},
            ],
        }
        resp = await client.post(
            f"{self.base_url}/chat/completions",
            json=body,
            headers={"Authorization": f"Bearer {self.api_key}"},
        )
        resp.raise_for_status()
        payload = resp.json()
        choices = payload.get("choices") or []
        text = ((choices[0].get("message") or {}).get("content") or "") if choices else ""
        usage = payload.get("usage") or {}
        return text, usage.get("prompt_tokens"), usage.get("completion_tokens")


class AnthropicProvider(BaseHttpLLMProvider):
    """Anthropic Messages API adapter."""

    def __init__(
        self,
        model_id: str,
        api_key: str | None,
        input_price_per_1k: float | None = None,
        output_price_per_1k: float | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        super().__init__(
            provider_name="anthropic",
            model_id=model_id,
            api_key=api_key,
            input_price_per_1k=input_price_per_1k,
            output_price_per_1k=output_price_per_1k,
            transport=transport,
        )

    async def verify_connectivity(self) -> tuple[bool, str]:
        if not self.api_key:
            return False, "ANTHROPIC_API_KEY is not configured."
        try:
            async with self._client(10) as client:
                resp = await client.get(
                    "https://api.anthropic.com/v1/models",
                    headers={"x-api-key": self.api_key, "anthropic-version": "2023-06-01"},
                )
                if resp.status_code == 200:
                    return True, f"Connected to Anthropic ({self.model_id})."
                return False, f"Anthropic preflight HTTP {resp.status_code}: {resp.text[:200]}"
        except Exception as exc:
            return False, f"Anthropic preflight error: {exc}"

    async def _invoke_once(
        self, client: httpx.AsyncClient, req: LLMCallRequest
    ) -> tuple[str, int | None, int | None]:
        body = {
            "model": self.model_id,
            "max_tokens": 2048,
            "temperature": req.temperature,
            "system": req.system_prompt,
            "messages": [{"role": "user", "content": req.user_prompt}],
        }
        resp = await client.post(
            "https://api.anthropic.com/v1/messages",
            json=body,
            headers={"x-api-key": self.api_key, "anthropic-version": "2023-06-01"},
        )
        resp.raise_for_status()
        payload = resp.json()
        content = payload.get("content") or []
        text = "".join(b.get("text", "") for b in content if b.get("type") == "text")
        usage = payload.get("usage") or {}
        return text, usage.get("input_tokens"), usage.get("output_tokens")


class DevSimulatorProvider(LLMProvider):
    """
    Explicitly labelled development-mode simulator for UI and pipeline integration tests.
    Strictly blocked from research runs; all responses carry is_simulated=True.
    """

    def __init__(self, model_id: str = "dev-simulator-v1") -> None:
        self.provider_name = "dev_simulator"
        self.model_id = model_id

    async def verify_connectivity(self) -> tuple[bool, str]:
        return True, "Development simulator active (excluded from scientific aggregation)."

    async def generate_structured_rules(self, req: LLMCallRequest) -> LLMCallResult:
        req_ts = datetime.now(timezone.utc)
        ev_meta: dict[str, Any] = req.metadata or {}
        cond = str(ev_meta.get("condition") or "condition_unavailable")
        act = str(ev_meta.get("action") or "action_unavailable")
        fpath = str(ev_meta.get("file") or "unknown.cpp")
        lines = ev_meta.get("lines") or [1, 1]
        ev_ids = list(ev_meta.get("evidence_ids") or [])
        cand_code = str(ev_meta.get("rule_candidate") or "D1")

        # Distinguish Hybrid (grounded in evidence) vs LLM-only (intentionally ungrounded placeholder note)
        is_llm_only = ev_meta.get("mode") == "llm_only"
        sim_rule = {
            "rules": [
                {
                    "rule_id": f"DEV-SIM-{cand_code}",
                    "natural_language_rule": (
                        f"[DEV_SIMULATED] When {cond}, perform {act}."
                        if not is_llm_only
                        else "[DEV_SIMULATED_UNGROUNDED] Simulated placeholder without static evidence."
                    ),
                    "rule_type": "Behavioral",
                    "condition": cond,
                    "action": act,
                    "constants": list(ev_meta.get("constants") or []),
                    "source_file": fpath,
                    "start_line": int(lines[0]) if lines else 1,
                    "end_line": int(lines[-1]) if lines else 1,
                    "evidence_ids": [] if is_llm_only else ev_ids,
                    "unsupported_assumptions": ["Simulated development response; not valid scientific evidence."],
                    "insufficient_evidence": False,
                }
            ]
        }
        raw_resp = json.dumps(sim_rule)
        parsed_rules, parsed_json = parse_structured_rule_response(raw_resp)
        resp_ts = datetime.now(timezone.utc)
        return LLMCallResult(
            provider=self.provider_name,
            model_id=self.model_id,
            prompt_version=req.prompt_version,
            temperature=req.temperature,
            request_timestamp=req_ts,
            response_timestamp=resp_ts,
            latency_ms=1.0,
            input_tokens=0,
            output_tokens=0,
            estimated_cost_usd=0.0,
            raw_request_text=req.user_prompt,
            raw_response_text=raw_resp,
            request_hash=sha256_text(req.user_prompt),
            response_hash=sha256_text(raw_resp),
            parsed_rules=parsed_rules,
            parsed_json=parsed_json,
            call_status="success",
            error_detail=None,
            is_simulated=True,
        )


def build_llm_provider(
    settings: Settings,
    provider_name: str | None = None,
    model_id: str | None = None,
    execution_mode: str = "research",
    transport: httpx.AsyncBaseTransport | None = None,
) -> LLMProvider:
    chosen_provider = (provider_name or settings.llm_provider).strip().lower()
    chosen_model = (model_id or settings.llm_model_id).strip()

    if chosen_provider == "dev_simulator":
        if execution_mode == "research":
            raise SimulationForbiddenError(
                "Development simulator is strictly forbidden in 'research' execution mode."
            )
        return DevSimulatorProvider(model_id=chosen_model or "dev-simulator-v1")

    if chosen_provider == "gemini":
        return GeminiProvider(
            model_id=chosen_model,
            api_key=settings.gemini_api_key,
            input_price_per_1k=settings.llm_input_price_per_1k,
            output_price_per_1k=settings.llm_output_price_per_1k,
            transport=transport,
        )
    if chosen_provider == "openai":
        return OpenAIProvider(
            model_id=chosen_model,
            api_key=settings.openai_api_key,
            base_url=settings.openai_base_url,
            input_price_per_1k=settings.llm_input_price_per_1k,
            output_price_per_1k=settings.llm_output_price_per_1k,
            transport=transport,
        )
    if chosen_provider == "anthropic":
        return AnthropicProvider(
            model_id=chosen_model,
            api_key=settings.anthropic_api_key,
            input_price_per_1k=settings.llm_input_price_per_1k,
            output_price_per_1k=settings.llm_output_price_per_1k,
            transport=transport,
        )
    raise ValueError(f"Unsupported LLM provider '{chosen_provider}'. Supported: gemini, openai, anthropic.")
