from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase

from apps.ask_ai.providers import AnthropicProvider, GeminiProvider

ANSWER = "word " * 1500
MESSAGES = [{"role": "system", "content": "Write a briefing."}, {"role": "user", "content": "Stories"}]
# What the longest briefings ask for (apps/briefing/summary.py).
BRIEFING_LIMIT = 4096


def answer_within(limit, thinking_tokens):
    """A model that thinks first and answers with whatever the limit leaves, a word per token."""
    words = ANSWER.split()[: max(limit - thinking_tokens, 0)]
    return " ".join(words), len(words)


class Test_ThinkingLeavesRoomForTheAnswer(SimpleTestCase):
    """Claude and Gemini count their thinking toward the output limit. A caller's max_tokens is
    how long an answer it wants, so thinking must not use it up: in December 2026 more than a
    quarter of Gemini's briefings stopped in the middle of a sentence. apps/ask_ai/providers.py"""

    @patch("apps.ask_ai.providers.genai.Client")
    def test_gemini_finishes_and_its_thinking_is_counted_as_paid_output(self, mock_client):
        def generate_content(model, contents, config):
            text, tokens = answer_within(config.max_output_tokens, 3900)
            usage = SimpleNamespace(
                prompt_token_count=4800, candidates_token_count=tokens, thoughts_token_count=3900
            )
            return SimpleNamespace(text=text, usage_metadata=usage)

        mock_client.return_value.models.generate_content.side_effect = generate_content
        provider = GeminiProvider()

        text = provider.generate(MESSAGES, "gemini", max_tokens=BRIEFING_LIMIT)

        self.assertEqual(text.split(), ANSWER.split())
        self.assertEqual(provider.get_last_usage(), (4800, 5400))

    @patch("apps.ask_ai.providers.genai.Client")
    def test_gemini_streaming_counts_its_thinking_and_answers_without_any(self, mock_client):
        for thoughts, expected in ((250, (20, 260)), (None, (20, 10))):
            with self.subTest(thoughts=thoughts):
                usage = SimpleNamespace(
                    prompt_token_count=20, candidates_token_count=10, thoughts_token_count=thoughts
                )
                mock_client.return_value.models.generate_content_stream.return_value = iter(
                    [SimpleNamespace(text="Hello", usage_metadata=usage)]
                )
                provider = GeminiProvider()

                self.assertEqual("".join(provider.stream_response(MESSAGES, "gemini")), "Hello")
                self.assertEqual(provider.get_last_usage(), expected)

    @patch("apps.ask_ai.providers.anthropic.Anthropic")
    def test_claude_finishes(self, mock_client):
        def create(max_tokens, **kwargs):
            text, tokens = answer_within(max_tokens, 3900)
            return SimpleNamespace(
                content=[SimpleNamespace(type="thinking"), SimpleNamespace(type="text", text=text)],
                usage=SimpleNamespace(input_tokens=7000, output_tokens=3900 + tokens),
            )

        mock_client.return_value.messages.create.side_effect = create

        text = AnthropicProvider().generate(MESSAGES, "claude", max_tokens=BRIEFING_LIMIT)

        self.assertEqual(text.split(), ANSWER.split())
