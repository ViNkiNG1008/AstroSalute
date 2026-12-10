"""Tests for the AI reading module. No real API calls: a fake client records the request."""

import json
import unittest
from datetime import date, datetime, timezone
from types import SimpleNamespace

import groq
import httpx

from jyotish.chart import compute_chart
from jyotish.reading import (
    GEMINI_DEFAULT_MODEL, GROQ_DEFAULT_MODEL, GROQ_SIMPLIFY_MODEL, MODEL, ReadingRefused, build_simplify_messages,
    build_system_prompt, build_user_message, chart_as_text, groq_wait_seconds, load_rules, stream_gemini_reading,
    stream_groq_reading, stream_groq_simple, stream_reading,
)
from google.genai import types as genai_types
from jyotish.analysis import reading_data

CHART = compute_chart(datetime(2000, 1, 1, 12, 0, tzinfo=timezone.utc), 28.6139, 77.2090).to_dict()


class FakeStream:
    def __init__(self, chunks, stop_reason):
        self.text_stream = iter(chunks)
        self._final = SimpleNamespace(stop_reason=stop_reason)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def get_final_message(self):
        return self._final


class FakeClient:
    def __init__(self, chunks=("Hello ", "world"), stop_reason="end_turn"):
        self.request = None
        self._stream = FakeStream(chunks, stop_reason)
        self.beta = SimpleNamespace(messages=SimpleNamespace(stream=self._record))

    def _record(self, **kwargs):
        self.request = kwargs
        return self._stream


class PromptTests(unittest.TestCase):
    def test_system_prompt_contains_rules(self):
        prompt = build_system_prompt()
        self.assertIn("<interpretation_rules>", prompt)
        self.assertIn("Kendras (1, 4, 7, 10)", prompt)
        self.assertEqual(prompt, build_system_prompt(load_rules()))

    def test_rules_with_braces_do_not_break_the_prompt(self):
        self.assertIn("{odd} rule", build_system_prompt("A {odd} rule"))

    def test_user_message_carries_chart_topic_language_and_date(self):
        msg = build_user_message(CHART, "career", "Hindi", today=date(2026, 12, 7))
        self.assertIn("Today's date: 2026-12-07", msg)
        self.assertIn("Topic: Career and work", msg)
        self.assertIn("Devanagari", msg)
        self.assertIn("DIVISIONAL CHARTS", msg)
        self.assertIn("\nD10 Dasamsa", msg)

    def test_every_topic_gets_the_full_chart(self):
        from jyotish.analysis import reading_data
        full = reading_data(compute_chart(datetime(2003, 8, 16, 0, 45, tzinfo=timezone.utc), 25.76, 84.15),
                            datetime(2026, 12, 10, tzinfo=timezone.utc))
        for topic in ("personality", "career", "marriage", "current_period"):
            sent = build_user_message(full, topic, "English")
            # Every planet, house, divisional chart, mahadasha and finding is in the tables.
            for p in full["planets"]:
                self.assertIn(f"\n{p['name']} | {p['sign']} | {p['degree_in_sign']} | {p['house']} |", sent)
            for h in full["houses"]:
                self.assertIn(f"\n{h['house']} | {h['sign']} | {h['lord']} ({h['lord_in_house']})", sent)
            for code in ("D2", "D4", "D9", "D10"):
                self.assertIn(f"\n{code} ", sent)
            for m in full["vimshottari_dasha"]["mahadashas"]:
                self.assertIn(f"{m['lord']} {m['start']} to {m['end']}", sent)
            for y in full["findings"]["yogas_and_doshas"]:
                self.assertIn(f"- {y['name']} [", sent)
            self.assertIn("Sade Sati:", sent)
            strength = next(iter(full["findings"]["planet_strength"].values()))
            self.assertNotIn("score", strength)  # points stay in the app, not in the reading
            self.assertFalse(any(f[:1] in "+-" for f in strength["factors"]))
            # Tables, not JSON: much smaller for Groq's per-minute limit.
            self.assertLess(len(sent), 0.75 * len(json.dumps(full, ensure_ascii=False, separators=(",", ":"))) + 600)

    def test_prompt_puts_interpretation_first(self):
        prompt = build_system_prompt()
        self.assertIn("The heart of the reading is interpretation", prompt)
        self.assertIn("Never show scores", prompt)
        self.assertIn("never 【】", prompt)


class GroqWaitTests(unittest.TestCase):
    @staticmethod
    def error(status, message, retry_after=None):
        headers = {"retry-after": retry_after} if retry_after else {}
        response = httpx.Response(status, headers=headers, request=httpx.Request("POST", "https://api.groq.test"))
        cls = groq.RateLimitError if status == 429 else groq.APIStatusError
        return cls(message, response=response, body=None)

    def test_busy_minute_waits(self):
        self.assertEqual(groq_wait_seconds(self.error(429, "tokens per minute (TPM): Limit 8000", "1")), 20)
        self.assertEqual(groq_wait_seconds(self.error(429, "tokens per minute (TPM)", "40")), 40)
        self.assertEqual(groq_wait_seconds(self.error(413, "Request too large ... (TPM)")), 20)
        self.assertLessEqual(groq_wait_seconds(self.error(429, "TPM", "999")), 65)

    def test_daily_limit_and_other_errors_do_not_wait(self):
        self.assertIsNone(groq_wait_seconds(self.error(429, "Rate limit reached on tokens per day (TPD)")))
        self.assertIsNone(groq_wait_seconds(self.error(500, "server error")))
        self.assertIsNone(groq_wait_seconds(ValueError("not an API error")))

    def test_own_question_requires_text(self):
        with self.assertRaises(ValueError):
            build_user_message(CHART, "question", "English", question="  ")
        msg = build_user_message(CHART, "question", "English", question="Job or business?")
        self.assertIn("Job or business?", msg)

    def test_unknown_topic_or_language_rejected(self):
        with self.assertRaises(ValueError):
            build_user_message(CHART, "lottery", "English")
        with self.assertRaises(ValueError):
            build_user_message(CHART, "career", "Klingon")


class StreamTests(unittest.TestCase):
    def test_streams_text_and_sends_expected_request(self):
        client = FakeClient()
        text = "".join(stream_reading(client, CHART, "personality", "English"))
        self.assertEqual(text, "Hello world")
        req = client.request
        self.assertEqual(req["model"], MODEL)
        self.assertEqual(req["fallbacks"], "default")
        self.assertIn("server-side-fallback-2026-07-01", req["betas"])
        self.assertEqual(req["system"][0]["cache_control"], {"type": "ephemeral"})
        self.assertIn("<chart>", req["messages"][0]["content"])
        self.assertNotIn("thinking", req)  # Opus 5.5 always thinks; only effort is set

    def test_refusal_raises(self):
        client = FakeClient(chunks=(), stop_reason="refusal")
        with self.assertRaises(ReadingRefused):
            "".join(stream_reading(client, CHART, "career", "English"))

    def test_truncation_is_marked(self):
        client = FakeClient(chunks=("Partial",), stop_reason="max_tokens")
        text = "".join(stream_reading(client, CHART, "career", "English"))
        self.assertIn("cut off", text)


def groq_chunk(content=None, finish_reason=None):
    delta = SimpleNamespace(content=content)
    return SimpleNamespace(choices=[SimpleNamespace(delta=delta, finish_reason=finish_reason)])


class FakeGroqClient:
    def __init__(self, chunks):
        self.request = None
        self._chunks = chunks
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._record))

    def _record(self, **kwargs):
        self.request = kwargs
        return iter(self._chunks)


class GroqStreamTests(unittest.TestCase):
    def test_streams_text_with_same_prompt(self):
        client = FakeGroqClient([
            groq_chunk("Namaste "), groq_chunk(None), SimpleNamespace(choices=[]),
            groq_chunk("ji"), groq_chunk(None, finish_reason="stop"),
        ])
        text = "".join(stream_groq_reading(client, CHART, "career", "Hindi"))
        self.assertEqual(text, "Namaste ji")
        req = client.request
        self.assertEqual(req["model"], GROQ_DEFAULT_MODEL)
        self.assertTrue(req["stream"])
        self.assertEqual(req["messages"][0], {"role": "system", "content": build_system_prompt()})
        self.assertIn("<chart>", req["messages"][1]["content"])
        self.assertFalse(req["include_reasoning"])  # gpt-oss: hide its reasoning

    def test_non_reasoning_model_gets_no_reasoning_params(self):
        client = FakeGroqClient([groq_chunk("ok", finish_reason="stop")])
        "".join(stream_groq_reading(client, CHART, "career", "English", model="llama-3.3-70b-versatile"))
        self.assertNotIn("include_reasoning", client.request)
        self.assertNotIn("reasoning_effort", client.request)

    def test_truncation_is_marked(self):
        client = FakeGroqClient([groq_chunk("Partial", finish_reason="length")])
        self.assertIn("cut off", "".join(stream_groq_reading(client, CHART, "career", "English")))



class SimplifyTests(unittest.TestCase):
    DETAILED = "## Career\nYou do well in service (10th lord Saturn in the 11th house)."

    def test_second_step_uses_its_own_model_and_gets_the_detailed_reading(self):
        client = FakeGroqClient([groq_chunk("You do well "), groq_chunk("helping people.", finish_reason="stop")])
        text = "".join(stream_groq_simple(client, self.DETAILED, "English"))
        self.assertEqual(text, "You do well helping people.")
        req = client.request
        self.assertEqual(req["model"], GROQ_SIMPLIFY_MODEL)
        self.assertNotEqual(GROQ_SIMPLIFY_MODEL, GROQ_DEFAULT_MODEL)  # separate per-model limit on Groq
        self.assertEqual(req["reasoning_effort"], "medium")
        self.assertFalse(req["include_reasoning"])
        self.assertIn(self.DETAILED, req["messages"][1]["content"])

    def test_simplify_prompt_keeps_meaning_language_and_safety(self):
        system = build_simplify_messages(self.DETAILED, "Hindi")[0]["content"]
        self.assertIn("Devanagari", system)
        for rule in ("Do not add any new claim", "आप क्या कर सकते हैं", "Never suggest buying a gemstone",
                     "Never predict death", "guidance to reflect on"):
            self.assertIn(rule, system)
        with self.assertRaises(ValueError):
            build_simplify_messages(self.DETAILED, "French")

    def test_simplify_keeps_planet_names_answers_first_and_hindi_headings(self):
        system = build_simplify_messages(self.DETAILED, "Hindi")[0]["content"]
        self.assertIn("keep the names of the main planets", system)
        self.assertIn("start with that answer", system)
        self.assertIn('heading "आप क्या कर सकते हैं"', system)
        english = build_simplify_messages(self.DETAILED, "English")[0]["content"]
        self.assertIn('heading "What you can do"', english)
        self.assertNotIn("आप क्या", english)  # an English reading must not get the Hindi heading


def gemini_chunk(text=None, finish_reason=None):
    return SimpleNamespace(text=text, candidates=[SimpleNamespace(finish_reason=finish_reason)])


class FakeGeminiClient:
    def __init__(self, chunks):
        self.request = None
        self._chunks = chunks
        self.models = SimpleNamespace(generate_content_stream=self._record)

    def _record(self, **kwargs):
        self.request = kwargs
        return iter(self._chunks)


class GeminiStreamTests(unittest.TestCase):
    def test_streams_text_with_same_prompt(self):
        client = FakeGeminiClient([gemini_chunk("Namaste "), gemini_chunk(None),
                                   gemini_chunk("ji", genai_types.FinishReason.STOP)])
        text = "".join(stream_gemini_reading(client, CHART, "career", "Hindi"))
        self.assertEqual(text, "Namaste ji")
        req = client.request
        self.assertEqual(req["model"], GEMINI_DEFAULT_MODEL)
        self.assertEqual(req["config"].system_instruction, build_system_prompt())
        self.assertIn("<chart>", req["contents"])
        self.assertIn("Devanagari", req["contents"])

    def test_truncation_is_marked(self):
        client = FakeGeminiClient([gemini_chunk("Partial", genai_types.FinishReason.MAX_TOKENS)])
        self.assertIn("cut off", "".join(stream_gemini_reading(client, CHART, "career", "English")))


class NodeDashaWordingTests(unittest.TestCase):
    def test_rahu_period_strength_is_explained_as_borrowed(self):
        # In 2000 this chart runs Rahu's mahadasha. Its strength comes from the lord of Rahu's sign,
        # which must not read as Rahu's own strength (the table rates Rahu separately).
        chart = compute_chart(datetime(2000, 1, 1, 12, 0, tzinfo=timezone.utc), 28.6139, 77.2090)
        text = chart_as_text(reading_data(chart, at=datetime(2000, 6, 1, tzinfo=timezone.utc)))
        line = next(l for l in text.splitlines() if l.startswith("Current mahadasha Rahu"))
        self.assertIn("so this period gives results with", line)
        self.assertIn("Rahu's own strength is in the table above", line)
        self.assertNotIn(", strength ", line)


if __name__ == "__main__":
    unittest.main()
