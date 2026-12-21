import unittest
from types import SimpleNamespace

from llm_client import reported_model, request_answer


class FakeRaw:
    def __init__(self, headers, content="Hallo.", model="alias-ha"):
        self.headers = headers
        self._response = SimpleNamespace(
            model=model, choices=[SimpleNamespace(message=SimpleNamespace(content=content))])

    def parse(self):
        return self._response


def client_with(raw):
    create = lambda **_: raw
    return SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(
        with_raw_response=SimpleNamespace(create=create))))


class ReportedModelTests(unittest.TestCase):
    def test_header_names_real_model(self):
        headers = {"x-litellm-model-name": "hosted_vllm/google/gemma-4-26B-A4B-it",
                   "x-litellm-attempted-fallbacks": "0"}
        self.assertEqual(reported_model(headers, "alias-ha"), "google/gemma-4-26B-A4B-it")

    def test_fallback_is_marked(self):
        headers = {"x-litellm-model-name": "hosted_vllm/openai/gpt-oss-120b",
                   "x-litellm-attempted-fallbacks": "1"}
        self.assertEqual(reported_model(headers, "alias-ha"), "openai/gpt-oss-120b (Ausweichmodell)")

    def test_without_header_body_model_is_used(self):
        self.assertEqual(reported_model({}, "alias-ha"), "alias-ha")

    def test_request_answer_returns_header_model(self):
        raw = FakeRaw({"x-litellm-model-name": "hosted_vllm/google/gemma-4-26B-A4B-it"}, " Hallo. ")
        self.assertEqual(request_answer(client_with(raw), []), ("Hallo.", "google/gemma-4-26B-A4B-it"))


if __name__ == "__main__":
    unittest.main()
