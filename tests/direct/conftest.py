import hashlib

import pytest


EXTRA_ACCOUNT_BALANCE = 10**21  # 1000 GEN: far more than any test deposits plus v0.6 tx fees


@pytest.fixture
def actors(direct_accounts, direct_vm):
    """Ten framework accounts plus twelve funded deterministic extras for capacity tests.

    genlayer-test 0.30.0 charges transaction fees against the sender's native balance, and only
    the ten framework accounts start funded. The ``stele-extra-*`` accounts are therefore
    funded here, otherwise a test that needs more than ten actors (for example a test that
    drives many parties) fails on fees, not on contract logic.
    """
    extra = [hashlib.sha256(f"stele-extra-{i}".encode()).digest()[:20] for i in range(12)]
    for account in extra:
        direct_vm.deal(account, EXTRA_ACCOUNT_BALANCE)
    return list(direct_accounts) + extra


@pytest.fixture(autouse=True)
def prompts(monkeypatch):
    """Deliver mocked LLM answers as text, exactly as GenVM v0.4 does on the network.

    With ``response_format="json"`` the v0.4 SDK receives the model answer as a JSON *string*
    and parses it itself. genlayer-test 0.30.0 pre-parses a JSON mock into a dict, which the
    SDK rejects ("JSON result is not text"), so every ruling would fail with a malformed
    model output. Returning the mock unchanged keeps the contract's real decode path under test.

    The fixture also records every prompt the contract sends, so a test can assert on what the
    validators were actually shown. It yields that list.
    """
    from gltest.direct import wasi_mock

    captured = []

    def handle(vm, data):
        prompt = data.get("prompt", "")
        captured.append(prompt)
        response = vm._match_llm_mock(prompt)
        if response is not None:
            return {"ok": response}
        return original(vm, data)

    original = wasi_mock._handle_llm_request
    monkeypatch.setattr(wasi_mock, "_handle_llm_request", handle)
    yield captured


@pytest.fixture(autouse=True)
def _latest_llm_mock_wins(direct_vm):
    """Make a later ``mock_llm`` for the same pattern replace the earlier one.

    genlayer-test appends mocks and answers with the first match, so a test that mocks a
    ruling in its setup and then re-mocks the same case with another ruling would keep
    receiving the first one. Replacing in place keeps hit-tracking indices stable.
    """
    original = direct_vm.mock_llm

    def mock_llm(prompt_pattern, response):
        for index, (pattern, _old) in enumerate(direct_vm._llm_mocks):
            if pattern.pattern == prompt_pattern:
                direct_vm._llm_mocks[index] = (pattern, response)
                return
        original(prompt_pattern, response)

    direct_vm.mock_llm = mock_llm
    yield
