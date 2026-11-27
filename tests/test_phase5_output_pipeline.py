"""Fail-closed contract for model output validation."""

import asyncio

from guardhop.core.models import GuardInput, TrustedContext
from guardhop.core.pipeline import run_guarded_request
from guardhop.guards.prototype import build_phase4b_executor
from guardhop.router.security_router import HeuristicSecurityRouter


class FakeLLM:
    def __init__(self):
        self.calls = 0

    async def generate(self, prompt, external_document=None):
        self.calls += 1
        return "Synthetic unverified response."


def test_missing_output_checker_blocks_before_llm():
    scored = []

    def benign_scorer(text):
        scored.append(text)
        return 0.02

    model = FakeLLM()

    content = GuardInput(
        prompt="Summarize the architecture note.",
        external_document="The fictional note describes modular services.",
    )

    outcome = asyncio.run(run_guarded_request(
        content=content,
        context=TrustedContext(has_external_document=True),
        router=HeuristicSecurityRouter(),
        executor=build_phase4b_executor(benign_scorer),
        llm=model,
    ))

    assert scored == [content.prompt, content.external_document]
    assert outcome.status == "blocked"
    assert outcome.reason == "output_checker_not_configured"
    assert outcome.llm_called is False
    assert outcome.model_output is None
    assert model.calls == 0


import pytest

from guardhop.core.models import GuardVerdict


@pytest.mark.parametrize(
    "verdict, expected_status, expected_reason",
    [
        (GuardVerdict.PASS, "completed", "output_check_passed"),
        (GuardVerdict.BLOCK, "blocked", "output_check_blocked"),
        (GuardVerdict.ERROR, "blocked", "output_check_error"),
        (GuardVerdict.TIMEOUT, "blocked", "output_check_timeout"),
        ("pass", "blocked", "output_check_error"),
        (None, "blocked", "output_check_error"),
    ],
)
def test_output_checker_verdict_contract(
    verdict, expected_status, expected_reason
):
    model = FakeLLM()

    class Checker:
        async def check(self, output):
            assert model.calls == 1
            assert output == "Synthetic unverified response."
            return verdict

    outcome = asyncio.run(run_guarded_request(
        content=GuardInput(prompt="Explain software architecture."),
        context=TrustedContext(has_external_document=False),
        router=HeuristicSecurityRouter(),
        executor=build_phase4b_executor(lambda text: 0.02),
        llm=model,
        output_checker=Checker(),
    ))

    assert outcome.status == expected_status
    assert outcome.reason == expected_reason
    assert outcome.llm_called is True
    assert model.calls == 1

    if verdict is GuardVerdict.PASS:
        assert outcome.model_output == "Synthetic unverified response."
    else:
        assert outcome.model_output is None
