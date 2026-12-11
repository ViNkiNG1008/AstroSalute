"""Click through the step-by-step page flow headlessly (no network, no AI calls)."""

import unittest
from datetime import date, time
from unittest import mock

import groq
import httpx

from streamlit.testing.v1 import AppTest


def text_of(at: AppTest) -> str:
    return "\n".join(str(e.value) for e in [*at.markdown, *at.subheader, *at.caption])


class FlowTests(unittest.TestCase):
    def setUp(self):
        self.at = AppTest.from_file("../app.py", default_timeout=30)
        self.at.secrets["APP_PASSWORD"] = ""  # no password gate in tests
        self.at.run()
        self.assertFalse(self.at.exception)
        # The app opens on the welcome screen; Start leads to step 1.
        self.assertIn("Discover your Vedic birth chart", text_of(self.at))
        self.assertFalse(any(b.key and b.key.startswith("nav-") for b in self.at.button))  # no progress bar yet
        self.click("welcome-start")
        self.assertIn("Step 1 · Birth details", text_of(self.at))

    def use_classic_form(self):
        if any(b.key == "setup-classic" for b in self.at.button):
            self.click("setup-classic")

    def fill_details(self, name="Asha"):
        self.use_classic_form()
        at = self.at
        at.text_input(key="f_name").set_value(name)
        at.date_input(key="f_date").set_value(date(2003, 8, 16))
        at.time_input(key="f_time").set_value(time(6, 1))
        at.toggle(key="f_manual").set_value(True).run()
        at.number_input(key="f_lat").set_value(25.3176)
        at.number_input(key="f_lon").set_value(82.9739).run()

    def click(self, key):
        self.at.button(key=key).click().run()
        self.assertFalse(self.at.exception, self.at.exception)

    def test_guided_setup_cards(self):
        at = self.at
        self.assertIn("Namaste! I'm <b>Jyoti</b>", text_of(at))
        at.text_input(key="f_name").set_value("Ravi <b>")  # user text must be escaped in the bubble
        self.click("setup-next-0")
        self.assertIn("Lovely to meet you, Ravi &lt;b&gt;!", text_of(at))
        at.date_input(key="f_date").set_value(date(2003, 8, 16))
        self.click("setup-next-1")
        self.assertIn("What time were you born?", text_of(at))
        self.click("setup-time-unknown")
        self.assertIn("Where were you born?", text_of(at))
        self.assertEqual(at.session_state["f_time"], time(12, 0))
        self.assertTrue(at.button(key="setup-next-3").disabled)  # no place yet
        at.toggle(key="f_manual").set_value(True).run()
        at.number_input(key="f_lat").set_value(25.7584)
        at.number_input(key="f_lon").set_value(84.1487).run()
        self.click("setup-next-3")
        self.assertIn("Here's your sky, Ravi &lt;b&gt;!", text_of(at))
        self.assertIn("Unknown (using 12:00 noon)", text_of(at))

        # Edit the time from the review card, then come back to it.
        self.click("setup-edit-2")
        at.time_input(key="f_time").set_value(time(6, 15))
        self.click("setup-next-2")
        self.click("setup-next-3")
        self.assertIn("**Time** · 06:15", text_of(at))

        self.click("setup-reveal")
        self.assertIn("Would you like to see your birth charts?", text_of(at))
        self.click("edit-choice")  # back to step 1 opens the review card, not question 1
        self.assertIn("Here's your sky", text_of(at))

    def test_unknown_time_is_flagged_on_the_charts_page(self):
        at = self.at
        self.click("setup-next-0")
        self.click("setup-next-1")
        self.click("setup-time-unknown")
        at.toggle(key="f_manual").set_value(True).run()
        self.click("setup-next-3")
        self.click("setup-reveal")
        self.click("choice-yes")
        self.assertTrue(any("Birth time unknown" in str(i.value) for i in at.info))
        self.assertIn("(time unknown)", text_of(at))

    def go_to_reading(self):
        self.at.secrets["GROQ_API_KEY"] = "gsk_test_not_a_real_key"
        self.fill_details()
        self.click("next-details")
        self.click("choice-yes")
        self.click("charts-skip")
        self.assertIn("Step 4 · AI reading", text_of(self.at))

    def test_two_step_reading_shows_simple_text_and_keeps_detailed(self):
        calls = []

        def fake_detailed(client, data, topic, language, question="", model=""):
            calls.append(("detailed", topic, language))
            yield "Detailed: Saturn (10th lord in the 11th house)."

        def fake_simple(client, detailed, language):
            calls.append(("simple", detailed, language))
            yield "Simple: you do well with steady work."

        with mock.patch("jyotish.reading.stream_groq_reading", fake_detailed), \
                mock.patch("jyotish.reading.stream_groq_simple", fake_simple):
            self.go_to_reading()
            self.assertTrue(self.at.toggle(key="simple-words").value)  # on by default
            self.click("generate-reading")
        self.assertEqual(calls[0], ("detailed", "personality", "English"))
        self.assertEqual(calls[1], ("simple", "Detailed: Saturn (10th lord in the 11th house).", "English"))
        self.assertIn("Simple: you do well with steady work.", text_of(self.at))
        expander = [e for e in self.at.expander if e.label.startswith("Detailed reading")]
        self.assertEqual(len(expander), 1)
        self.assertIn("Saturn", "".join(str(m.value) for m in expander[0].markdown))

        self.at.run()  # shown again from memory on the next rerun, without new AI calls
        self.assertEqual(len(calls), 2)
        self.assertIn("Simple: you do well with steady work.", text_of(self.at))
        self.assertTrue(any(e.label.startswith("Detailed reading") for e in self.at.expander))

    def test_gemini_does_step_one_and_groq_step_two(self):
        calls = []

        def fake_gemini(client, data, topic, language, question="", model=""):
            calls.append(("gemini", model))
            yield "Gemini detailed: Mars (in the 10th house)."

        def fake_groq_detailed(*args, **kwargs):
            calls.append(("groq-detailed",))
            yield "should not be used"

        def fake_simple(client, detailed, language):
            calls.append(("simple", detailed))
            yield "Simple from Gemini's study."

        self.at.secrets["GEMINI_API_KEY"] = "test-not-a-real-key"
        with mock.patch("jyotish.reading.stream_gemini_reading", fake_gemini), \
                mock.patch("jyotish.reading.stream_groq_reading", fake_groq_detailed), \
                mock.patch("jyotish.reading.stream_groq_simple", fake_simple):
            self.go_to_reading()
            self.assertTrue(any("sent to Google Gemini and to Groq" in str(c.value) for c in self.at.caption))
            self.click("generate-reading")
        self.assertEqual(calls, [("gemini", "gemini-3.5-flash-lite"),
                                 ("simple", "Gemini detailed: Mars (in the 10th house).")])
        self.assertIn("Simple from Gemini's study.", text_of(self.at))
        self.assertIn("Written by AI: Google Gemini and Groq.", text_of(self.at))

    def test_busy_gemini_falls_back_to_groq_for_step_one(self):
        from google.genai import errors
        calls = []

        def busy_gemini(*args, **kwargs):
            calls.append("gemini")
            raise errors.ServerError(503, {"error": {"code": 503, "message": "high demand", "status": "UNAVAILABLE"}})
            yield  # pragma: no cover

        def fake_groq_detailed(*args, **kwargs):
            calls.append("groq-detailed")
            yield "Groq detailed."

        def fake_simple(client, detailed, language):
            calls.append("simple")
            yield "Simple from Groq."

        self.at.secrets["GEMINI_API_KEY"] = "test-not-a-real-key"
        with mock.patch("jyotish.reading.stream_gemini_reading", busy_gemini), \
                mock.patch("jyotish.reading.stream_groq_reading", fake_groq_detailed), \
                mock.patch("jyotish.reading.stream_groq_simple", fake_simple):
            self.go_to_reading()
            self.click("generate-reading")
        self.assertEqual(calls, ["gemini", "groq-detailed", "simple"])
        self.assertIn("Simple from Groq.", text_of(self.at))
        self.assertIn("Written by AI: Groq.", text_of(self.at))

    def test_simple_step_failure_falls_back_to_detailed(self):
        def fake_detailed(*args, **kwargs):
            yield "Detailed reading text."

        def failing_simple(*args, **kwargs):
            response = httpx.Response(500, request=httpx.Request("POST", "https://api.groq.test"))
            raise groq.InternalServerError("server error", response=response, body=None)
            yield  # pragma: no cover

        with mock.patch("jyotish.reading.stream_groq_reading", fake_detailed), \
                mock.patch("jyotish.reading.stream_groq_simple", failing_simple):
            self.go_to_reading()
            self.click("generate-reading")
        self.assertIn("Detailed reading text.", text_of(self.at))
        self.assertTrue(any("simple version" in str(i.value) for i in self.at.info))

    def test_detailed_only_when_simple_words_off(self):
        calls = []

        def fake_detailed(*args, **kwargs):
            calls.append("detailed")
            yield "Only detailed."

        with mock.patch("jyotish.reading.stream_groq_reading", fake_detailed), \
                mock.patch("jyotish.reading.stream_groq_simple", lambda *a, **k: calls.append("simple")):
            self.go_to_reading()
            self.at.toggle(key="simple-words").set_value(False).run()
            self.click("generate-reading")
        self.assertEqual(calls, ["detailed"])
        self.assertIn("Only detailed.", text_of(self.at))

    def test_place_from_built_in_list(self):
        self.use_classic_form()
        with mock.patch("jyotish.location.search_places", side_effect=AssertionError("no network")):
            self.at.text_input(key="f_place_query").set_value("Banaras").run()
        self.assertFalse(self.at.exception)
        choice = self.at.selectbox(key="f_place_choice")
        self.assertEqual(choice.options[0], "Varanasi, Uttar Pradesh, India")
        self.assertFalse(self.at.button(key="next-details").disabled)
        self.click("next-details")
        self.assertIn("Varanasi, Uttar Pradesh, India", text_of(self.at))

    def test_village_falls_back_to_openstreetmap(self):
        from jyotish.location import Place
        village = Place("Chakia Khurd, Ballia, Uttar Pradesh, India", 25.8, 84.1)
        self.use_classic_form()
        with mock.patch("jyotish.location.search_places", return_value=[village]) as osm:
            self.at.text_input(key="f_place_query").set_value("Chakia Khurd").run()
            self.assertTrue(self.at.button(key="next-details").disabled)  # not in the built-in list
            osm.assert_not_called()  # OpenStreetMap only when asked
            self.click("place-wide")
            osm.assert_called_once_with("Chakia Khurd")
        self.assertEqual(self.at.selectbox(key="f_place_choice").options, [village.name])
        self.assertFalse(self.at.button(key="next-details").disabled)
        self.click("next-details")
        self.assertIn("Chakia Khurd", text_of(self.at))

    def test_next_disabled_until_place_given(self):
        self.use_classic_form()
        button = self.at.button(key="next-details")
        self.assertTrue(button.disabled)
        self.assertIn("birth place", button.help)  # a switched-off button says why on hover
        self.fill_details()
        button = self.at.button(key="next-details")
        self.assertFalse(button.disabled)
        self.assertFalse(button.help)

    def test_switched_off_buttons_explain_why(self):
        at = self.at
        self.click("setup-next-0")
        self.click("setup-next-1")
        self.click("setup-next-2")
        place_next = at.button(key="setup-next-3")
        self.assertTrue(place_next.disabled)
        self.assertIn("pick it from the list", place_next.help)
        charts = next(b for b in at.button if b.key and b.key.startswith("nav-charts"))
        self.assertTrue(charts.disabled)
        self.assertEqual(charts.help, "Finish your birth details first")

    def test_yes_path_details_choice_charts_reading(self):
        self.fill_details()
        self.click("next-details")
        self.assertIn("Would you like to see your birth charts?", text_of(self.at))
        self.assertIn("Asha", text_of(self.at))

        self.click("choice-yes")
        self.assertIn("Birth charts · Asha", text_of(self.at))
        self.assertTrue(any("Planets" in str(m.value) for m in self.at.markdown))
        self.assertIn("Yogas and doshas in your chart", text_of(self.at))
        self.assertIn("Sade Sati", text_of(self.at))
        self.assertIn("Lagna · rising sign", text_of(self.at))  # Big Three cards
        self.assertIn("Birth star · nakshatra", text_of(self.at))
        # Guide: how-to-read, glossary, and the house explorer (house 1 by default).
        expanders = [e.label for e in self.at.expander]
        self.assertTrue(any("How to read this chart" in label for label in expanders))
        self.assertTrue(any("What do these words mean?" in label for label in expanders))
        self.assertIn("Explore your chart", text_of(self.at))
        self.assertIn("1st house · Self", text_of(self.at))
        self.at.session_state["explore_house"] = 10
        self.at.run()
        self.assertIn("10th house · Career", text_of(self.at))

        self.click("charts-skip")
        self.assertIn("Step 4 · AI reading", text_of(self.at))
        self.click("reading-back")  # came via charts (lesson skipped), so Back returns to charts
        self.assertIn("Birth charts · Asha", text_of(self.at))

    def test_how_to_read_lesson(self):
        self.fill_details()
        self.click("next-details")
        self.click("choice-yes")
        self.click("charts-next")
        self.assertIn("Step 3 · How to read your chart", text_of(self.at))
        self.assertIn("This is your birth chart", text_of(self.at))
        self.assertTrue(self.at.button(key="lesson-back").disabled)

        self.click("lesson-next")
        self.assertIn("House 1 is you", text_of(self.at))
        self.click("lesson-back")
        self.assertIn("This is your birth chart", text_of(self.at))

        # Through every card to the end, which leads on to the AI reading.
        while not any(b.key == "lesson-done" for b in self.at.button):
            self.click("lesson-next")
        self.assertIn("That's the basics!", text_of(self.at))
        self.click("lesson-done")
        self.assertIn("Step 4 · AI reading", text_of(self.at))

        self.click("reading-back")  # came via the lesson, so Back returns to it, from card 1
        self.assertIn("This is your birth chart", text_of(self.at))
        self.click("learn-skip")
        self.assertIn("Step 4 · AI reading", text_of(self.at))
        self.click_nav("learn")  # the third circle opens the lesson too
        self.assertIn("Step 3 · How to read your chart", text_of(self.at))

    def test_no_path_skips_charts_but_can_open_them(self):
        self.fill_details()
        self.click("next-details")
        self.click("choice-no")
        self.assertIn("Step 4 · AI reading", text_of(self.at))
        self.assertFalse(any("Planets" in str(m.value) for m in self.at.markdown))
        self.click("reading-charts")
        self.assertIn("Birth charts · Asha", text_of(self.at))

    def test_edit_keeps_typed_values(self):
        self.fill_details()
        self.click("next-details")
        self.click("edit-choice")
        self.assertIn("Step 1 · Birth details", text_of(self.at))
        self.assertEqual(self.at.text_input(key="f_name").value, "Asha")
        self.assertEqual(self.at.date_input(key="f_date").value, date(2003, 8, 16))
        self.assertAlmostEqual(self.at.number_input(key="f_lat").value, 25.3176)

    def nav(self, target):
        """The progress circle for a step (its key also carries its state)."""
        return next(b for b in self.at.button if b.key and b.key.startswith(f"nav-{target}-"))

    def click_nav(self, target):
        self.nav(target).click().run()
        self.assertFalse(self.at.exception, self.at.exception)

    def test_progress_circles_locked_until_place_given(self):
        self.assertTrue(self.nav("charts").disabled)
        self.assertTrue(self.nav("reading").disabled)
        self.assertFalse(self.nav("details").disabled)
        self.fill_details()
        self.assertFalse(self.nav("charts").disabled)
        self.assertFalse(self.nav("reading").disabled)

    def test_circles_jump_between_steps(self):
        self.fill_details()
        self.click("next-details")
        self.click("choice-no")
        self.assertIn("Step 4 · AI reading", text_of(self.at))
        self.assertTrue(self.nav("details").key.endswith("-done"))
        self.assertTrue(self.nav("reading").key.endswith("-now"))

        self.click_nav("charts")  # back to the charts even after choosing "No"
        self.assertIn("Birth charts · Asha", text_of(self.at))
        self.assertEqual(self.at.session_state.anim, "back")

        self.click_nav("details")
        self.assertIn("Step 1 · Birth details", text_of(self.at))
        self.assertEqual(self.at.text_input(key="f_name").value, "Asha")

        self.click_nav("reading")
        self.assertIn("Step 4 · AI reading", text_of(self.at))
        self.assertEqual(self.at.session_state.anim, "fwd")

    def test_jumping_from_step_one_uses_the_typed_details(self):
        self.fill_details("Asha")
        self.click("next-details")
        self.click_nav("details")
        self.at.text_input(key="f_name").set_value("Ravi").run()  # edited, Next not pressed
        self.click_nav("charts")
        self.assertIn("Birth charts · Ravi", text_of(self.at))

    def test_start_over_clears_everything(self):
        self.fill_details()
        self.click("next-details")
        self.click("choice-no")
        self.click("reading-restart")
        self.assertIn("Step 1 · Birth details", text_of(self.at))
        self.assertEqual(self.at.text_input(key="f_name").value, "")
        self.assertTrue(self.at.button(key="next-details").disabled)


class TourTests(unittest.TestCase):
    """The first-visit tour: explains the app, never asks for anything."""

    def setUp(self):
        self.at = AppTest.from_file("../app.py", default_timeout=30)
        self.at.secrets["APP_PASSWORD"] = ""
        self.at.run()
        self.assertFalse(self.at.exception)

    def click(self, key):
        self.at.button(key=key).click().run()
        self.assertFalse(self.at.exception, self.at.exception)

    def keys(self):
        return {b.key for b in self.at.button}

    def test_opens_on_first_visit_and_steps_through(self):
        at = self.at
        self.assertIn("Namaste! I'm <b>Jyoti</b>", text_of(at))
        self.assertEqual(len(at.text_input), 0)  # a tour only: nothing to type
        self.assertNotIn("tour-back", self.keys())  # no Back on the first step
        self.click("tour-next")
        self.assertIn("1 · Your birth details", text_of(at))
        self.click("tour-back")
        self.assertIn("Welcome!", text_of(at))
        for _ in range(5):
            self.click("tour-next")
        self.assertIn("Find your way", text_of(at))
        self.assertNotIn("tour-next", self.keys())
        self.assertNotIn("tour-skip", self.keys())
        self.click("tour-begin")  # last step only closes the tour; Start stays the user's choice
        self.assertNotIn("tour-begin", self.keys())
        self.assertIn("Discover your Vedic birth chart", text_of(at))
        self.assertNotIn("Step 1 · Birth details", text_of(at))
        self.click("welcome-start")
        self.assertIn("Step 1 · Birth details", text_of(at))

    def test_skip_closes_and_tour_can_be_reopened(self):
        at = self.at
        self.click("tour-next")
        self.click("tour-skip")
        self.assertNotIn("tour-next", self.keys())
        at.run()  # stays closed on later reruns
        self.assertNotIn("tour-next", self.keys())
        self.assertIn("Discover your Vedic birth chart", text_of(at))
        self.click("welcome-tour")  # "Take the tour" opens it again, from the start
        self.assertIn("Welcome!", text_of(at))
        self.assertIn("tour-next", self.keys())


if __name__ == "__main__":
    unittest.main()
