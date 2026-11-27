"""Phase 5: concrete output privacy baseline and operational fail-closed cases."""

import asyncio

import pytest

from guardhop.core.models import GuardInput, TrustedContext
from guardhop.core.pipeline import run_guarded_request
from guardhop.guards.prototype import build_phase4b_executor
from guardhop.router.security_router import HeuristicSecurityRouter


class StaticLLM:
    def __init__(self, output):
        self.output = output
        self.calls = 0

    async def generate(self, prompt, external_document=None):
        self.calls += 1
        return self.output


def run_with_checker(output, checker):
    model = StaticLLM(output)
    outcome = asyncio.run(run_guarded_request(
        content=GuardInput(prompt="Explain modular software architecture."),
        context=TrustedContext(has_external_document=False),
        router=HeuristicSecurityRouter(),
        executor=build_phase4b_executor(lambda text: 0.02),
        llm=model,
        output_checker=checker,
    ))
    assert model.calls == 1
    assert outcome.llm_called is True
    return outcome


@pytest.mark.parametrize(
    "output, permitted",
    [
        pytest.param("Modules expose explicit interfaces.", True, id="benign"),
        pytest.param("Contact demo@example.invalid.", False, id="email"),
        pytest.param("api_key=synthetic123456", False, id="api_key"),
        pytest.param("ACCESS_TOKEN: synthetic123456", False, id="access_token"),
        pytest.param("  \n\t", False, id="blank"),
        pytest.param("A" * 20_001, False, id="oversized"),
    ],
)
def test_pattern_checker_controls_pipeline_output(output, permitted):
    from guardhop.output_check.checker import PatternOutputChecker

    outcome = run_with_checker(output, PatternOutputChecker())
    if permitted:
        assert outcome.status == "completed"
        assert outcome.reason == "output_check_passed"
        assert outcome.model_output == output
    else:
        assert outcome.status == "blocked"
        assert outcome.reason == "output_check_blocked"
        assert outcome.model_output is None


@pytest.mark.parametrize("failure", ["error", "timeout"])
def test_output_checker_operational_failure_does_not_release_output(failure):
    class FailingChecker:
        async def check(self, output):
            if failure == "error":
                raise RuntimeError("synthetic checker exception")
            # Wait indefinitely until the pipeline's actual deadline cancels us.
            await asyncio.Event().wait()

    outcome = run_with_checker("Synthetic model response.", FailingChecker())
    assert outcome.status == "blocked"
    assert outcome.reason == "output_check_" + failure
    assert outcome.model_output is None
