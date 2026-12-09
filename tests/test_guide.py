"""Checks for the plain-language guide: house explainer, glossary hints and house map."""

import unittest

from jyotish.analysis import analyse
from jyotish.guide import COLUMN_HELP, GLOSSARY, HOUSE_SHORT, HOW_TO_READ, explain_house, lesson_cards
from jyotish.render import house_map_svg
from test_analysis import ARIES, CANCER, LEO, LIBRA, TAURUS, TODAY, make_chart


def explain(chart, house):
    return explain_house(chart, analyse(chart, TODAY), house)


class ExplainHouseTests(unittest.TestCase):
    def test_every_house_explains_sign_and_lord(self):
        chart = make_chart(ARIES)
        for house in range(1, 13):
            text = explain(chart, house)
            self.assertIn("**Sign:**", text)
            self.assertIn("**Lord:**", text)
            self.assertNotIn(" a independent", text)

    def test_lagna_is_named_in_house_one_only(self):
        chart = make_chart(ARIES)
        self.assertIn("**Lagna**", explain(chart, 1))
        self.assertNotIn("**Lagna**", explain(chart, 5))

    def test_planet_in_house_with_dignity_and_retrograde(self):
        # Cancer lagna, Jupiter exalted in Cancer -> 1st house.
        text = explain(make_chart(CANCER, Jupiter=(CANCER, 5)), 1)
        self.assertIn("**Jupiter** brings wisdom", text)
        self.assertIn("exalted", text)

    def test_empty_house_is_explained_through_its_lord(self):
        chart = make_chart(ARIES)
        empty = next(h for h in chart.houses() if not h["occupants"])
        self.assertIn("An empty house is normal", explain(chart, empty["house"]))

    def test_lord_in_its_own_house(self):
        # Leo lagna with the Sun in Leo: the 1st lord sits in the 1st.
        self.assertIn("sits in this same house", explain(make_chart(LEO, Sun=(LEO, 10)), 1))

    def test_lord_in_dusthana_warns_of_effort(self):
        # Aries lagna: the 1st lord Mars in Virgo is in the 6th house.
        text = explain(make_chart(ARIES, Mars=(5, 5)), 1)
        self.assertIn("6th house", text)
        self.assertIn("delays or extra effort", text)

    def test_mangal_dosha_mentioned_for_seventh_house(self):
        chart = make_chart(LIBRA, Mars=(ARIES, 10), Jupiter=(TAURUS, 5))  # cancelled: own sign
        self.assertIn("present but cancelled", explain(chart, 7))

    def test_current_dasha_focus(self):
        chart = make_chart(ARIES)
        dasha = analyse(chart, TODAY).dasha
        focus = int(dasha["mahadasha"]["brings_up"][0].split("th house")[0].rstrip("stndr"))
        self.assertIn("**Right now:**", explain(chart, focus))


class LessonTests(unittest.TestCase):
    def test_cards_use_the_persons_chart(self):
        chart = make_chart(LEO, Sun=(LEO, 10))
        cards = lesson_cards(chart, analyse(chart, TODAY))
        titles = [c["title"] for c in cards]
        self.assertEqual(titles[0], "This is your birth chart")
        self.assertIn("House 1 is you", titles)
        self.assertIn("Leo", cards[1]["body"])
        self.assertIn("What is active right now", titles)
        self.assertIn("That's the basics!", cards[-1]["body"])
        for card in cards:
            self.assertTrue(card["svg"].startswith("<svg") and card["svg"].endswith("</svg>"))
            self.assertNotIn("\n\n", card["svg"])

    def test_animations_per_card(self):
        chart = make_chart(ARIES)
        cards = {c["title"]: c["svg"] for c in lesson_cards(chart, analyse(chart, TODAY))}
        self.assertIn('class="lsn-draw"', cards["This is your birth chart"])
        self.assertIn("lsn-glow", cards["House 1 is you"])
        self.assertEqual(cards["House 1 is you"].count("lsn-pop"), 1)  # only house 1's number
        self.assertEqual(cards["12 houses, counted anticlockwise"].count("lsn-pop"), 12)
        self.assertIn("lsn-fade", cards["Each house has a sign"])
        self.assertIn("lsn-pop", cards["Planets sit in houses"])
        self.assertIn("lsn-arrow", cards["Every house has a lord"])

    def test_lord_card_picks_a_house_whose_lord_is_elsewhere(self):
        chart = make_chart(ARIES)
        card = next(c for c in lesson_cards(chart, analyse(chart, TODAY)) if c["title"] == "Every house has a lord")
        self.assertIn("The arrow shows", card["body"])


class GuideTextTests(unittest.TestCase):
    def test_glossary_and_hints_cover_the_table_columns(self):
        for column in ("Nakshatra", "Dignity", "Vargottama", "Retrograde", "Lord placed in house", "D9", "Mahadasha"):
            self.assertTrue(COLUMN_HELP[column])
        for term in ("Lagna (ascendant)", "Sade Sati", "Yogakaraka", "Kendra", "Dusthana"):
            self.assertIn(term, GLOSSARY)

    def test_how_to_read_lists_all_houses_signs_and_planets(self):
        self.assertIn("**12.**", HOW_TO_READ)
        self.assertIn("12 = Pisces", HOW_TO_READ)
        self.assertIn("Ju = Jupiter", HOW_TO_READ)

    def test_house_map_has_all_twelve_labels(self):
        svg = house_map_svg(HOUSE_SHORT)
        for label in HOUSE_SHORT.values():
            self.assertIn(f">{label}</text>", svg)
        self.assertNotIn("\n\n", svg)  # blank lines would break Streamlit's markdown


if __name__ == "__main__":
    unittest.main()
