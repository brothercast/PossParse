"""
Test setup: a throwaway SQLite database and a stand-in for Gemini.

No test talks to the real model. `fake_ai` replaces the one function every
model call goes through (ai_service.send_request_to_gemini), so the JSON
parsing, prompts, routes and database code all run for real.
"""
import json
import os
import sys
import tempfile

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

_tmp = tempfile.mkdtemp(prefix="sspec-test-")
# Set SSPEC_TEST_DATABASE_URI to run the same tests against PostgreSQL (use an empty, disposable database).
os.environ["SQLALCHEMY_DATABASE_URI"] = os.environ.get("SSPEC_TEST_DATABASE_URI") or "sqlite:///" + os.path.join(_tmp, "test.db")
os.environ["SECRET_KEY"] = "test-key"
os.environ["SSPEC_EVIDENCE_DIR"] = os.path.join(_tmp, "evidence")
os.environ["FLASK_DEBUG"] = "1"          # enables the /debug sample-data route
os.environ.setdefault("GOOGLE_GEMINI_API", "test-not-a-real-key")

import ai_service  # noqa: E402
import app as app_module  # noqa: E402


class FakeAI:
    """Queue replies by a substring of the prompt; anything else gets `default`."""

    def __init__(self):
        self.rules = []
        self.calls = []
        self.default = {"text": "stub"}

    def when(self, needle, reply):
        self.rules.append((needle, reply))

    async def __call__(self, messages, generation_config=None, model=None, logger=None):
        prompt = "\n".join(m.get("content", "") for m in messages)
        system = getattr(generation_config, "system_instruction", None) or ""
        self.calls.append({"prompt": prompt, "system": system, "config": generation_config})
        for needle, reply in self.rules:
            if needle in prompt or needle in system:
                if isinstance(reply, Exception):
                    raise reply
                return reply if isinstance(reply, str) else json.dumps(reply)
        return json.dumps(self.default)


@pytest.fixture()
def fake_ai(monkeypatch):
    fake = FakeAI()
    monkeypatch.setattr(ai_service, "send_request_to_gemini", fake)
    # Retries would only slow failures down in tests
    real = ai_service.generate_chat_response

    async def no_retry(*args, **kwargs):
        kwargs["retries"] = 1
        return await real(*args, **kwargs)

    monkeypatch.setattr(ai_service, "generate_chat_response", no_retry)
    import routes, utilities
    for mod in (routes, utilities):
        if hasattr(mod, "generate_chat_response"):
            monkeypatch.setattr(mod, "generate_chat_response", no_retry)
    # Image generation runs in a background thread against the real API
    fake.image_requests = []
    monkeypatch.setattr(routes, "_start_image_generation",
                        lambda prompt, ssol_id: fake.image_requests.append(ssol_id))
    return fake


@pytest.fixture()
def client(fake_ai):
    return app_module.app.test_client()


@pytest.fixture()
def sample(client):
    """A sample SSOL made by the /debug route. Returns (ssol_id, [cos dicts])."""
    response = client.get("/debug")
    assert response.status_code == 302
    ssol_id = response.headers["Location"].rsplit("/", 1)[1]
    with app_module.app.app_context():
        from speculate import list_cos_for_ssol
        return ssol_id, list_cos_for_ssol(ssol_id)
