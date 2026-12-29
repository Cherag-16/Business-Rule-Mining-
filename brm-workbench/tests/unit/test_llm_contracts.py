"""Unit tests for LLM contracts, provider error handling, and research-mode simulator lock."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import httpx
import pytest

WORKBENCH_ROOT = Path(__file__).resolve().parents[2]
API_ROOT = WORKBENCH_ROOT / "services" / "api"
for p in (str(WORKBENCH_ROOT), str(API_ROOT)):
    if p not in sys.path:
        sys.path.insert(0, p)

from app.core.config import Settings  # noqa: E402
from app.llm import (  # noqa: E402
    GeminiProvider,
    LLMCallRequest,
    OpenAIProvider,
    SimulationForbiddenError,
    build_llm_provider,
)


def _sample_req() -> LLMCallRequest:
    return LLMCallRequest(
        system_prompt="Extract business rules using ONLY supplied source evidence.",
        user_prompt="Evidence S1: if (creditScore >= 700 && annualIncome > 50000) { S2: return true; }",
        prompt_version="hybrid-s2r-v1.0.0",
        temperature=0.0,
        timeout_seconds=5,
        max_retries=1,
    )


@pytest.mark.asyncio
async def test_valid_structured_response_gemini() -> None:
    payload = {
        "candidates": [
            {
                "content": {
                    "parts": [
                        {
                            "text": json.dumps(
                                {
                                    "rules": [
                                        {
                                            "rule_id": "R1",
                                            "natural_language_rule": (
                                                "Approve the loan when credit score is at least 700 "
                                                "and annual income exceeds 50000."
                                            ),
                                            "rule_type": "Behavioral",
                                            "condition": "creditScore >= 700 && annualIncome > 50000",
                                            "action": "return true;",
                                            "constants": ["700", "50000"],
                                            "source_file": "loan.cpp",
                                            "start_line": 2,
                                            "end_line": 3,
                                            "evidence_ids": ["S1", "S2"],
                                            "unsupported_assumptions": [],
                                            "insufficient_evidence": False,
                                        }
                                    ]
                                }
                            )
                        }
                    ]
                }
            }
        ],
        "usageMetadata": {"promptTokenCount": 140, "candidatesTokenCount": 75},
    }
    transport = httpx.MockTransport(lambda _req: httpx.Response(200, json=payload))
    provider = GeminiProvider(model_id="gemini-2.5-flash", api_key="test-key", transport=transport)
    res = await provider.generate_structured_rules(_sample_req())
    assert res.call_status == "success"
    assert res.is_simulated is False
    assert res.input_tokens == 140
    assert res.output_tokens == 75
    assert len(res.parsed_rules) == 1
    assert res.parsed_rules[0].evidence_ids == ["S1", "S2"]
    assert len(res.request_hash) == 64 and len(res.response_hash) == 64


@pytest.mark.asyncio
async def test_malformed_response_recorded_as_failure_no_fallback() -> None:
    payload = {"candidates": [{"content": {"parts": [{"text": "This is NOT valid JSON at all"}]}}]}
    transport = httpx.MockTransport(lambda _req: httpx.Response(200, json=payload))
    provider = GeminiProvider(model_id="gemini-2.5-flash", api_key="test-key", transport=transport)
    res = await provider.generate_structured_rules(_sample_req())
    assert res.call_status == "malformed_output"
    assert res.parsed_rules == []
    assert res.is_simulated is False


@pytest.mark.asyncio
async def test_api_timeout_auth_and_rate_limit_no_silent_fallback() -> None:
    def _timeout(_req: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out")

    p_timeout = GeminiProvider(model_id="gemini-2.5-flash", api_key="test-key", transport=httpx.MockTransport(_timeout))
    r_timeout = await p_timeout.generate_structured_rules(_sample_req())
    assert r_timeout.call_status == "timeout"
    assert r_timeout.parsed_rules == []

    p_auth = OpenAIProvider(
        model_id="gpt-4o-mini",
        api_key="bad-key",
        transport=httpx.MockTransport(lambda _req: httpx.Response(401, json={"error": "unauthorized"})),
    )
    r_auth = await p_auth.generate_structured_rules(_sample_req())
    assert r_auth.call_status == "auth_error"
    assert r_auth.parsed_rules == []

    p_rl = OpenAIProvider(
        model_id="gpt-4o-mini",
        api_key="key",
        transport=httpx.MockTransport(lambda _req: httpx.Response(429, json={"error": "rate limit"})),
    )
    r_rl = await p_rl.generate_structured_rules(_sample_req())
    assert r_rl.call_status == "rate_limit"
    assert r_rl.parsed_rules == []


def test_research_mode_forbids_simulator() -> None:
    settings = Settings()
    with pytest.raises(SimulationForbiddenError):
        build_llm_provider(settings, provider_name="dev_simulator", execution_mode="research")

    dev_p = build_llm_provider(settings, provider_name="dev_simulator", execution_mode="development")
    assert dev_p.provider_name == "dev_simulator"
