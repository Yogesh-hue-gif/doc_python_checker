
from __future__ import annotations

import unittest

from engines.spelling import check_spelling
from engines.suite import run_all_engines
from models import DocBlock


class OfflineSpellingTests(unittest.TestCase):

    def test_general_dictionary_detects_words_absent_from_profiles(self):
        text = "The sensor recieved the measurment during testing."
        findings = check_spelling(text)

        replacements = {
            item["original"].casefold(): item["suggestion"].casefold()
            for item in findings
        }

        self.assertEqual(replacements.get("recieved"), "received")
        self.assertEqual(replacements.get("measurment"), "measurement")

    def test_contextual_confusions_of_valid_words(self):
        text = (
            "The results are form the test. "
            "The pubic access is restricted. "
            "Your welcome."
        )

        findings = check_spelling(text)

        replacements = {
            item["original"].casefold(): item["suggestion"].casefold()
            for item in findings
        }

        self.assertEqual(replacements.get("are form"), "are from")
        self.assertEqual(replacements.get("pubic"), "public")
        self.assertEqual(replacements.get("your"), "you're")

    def test_correct_technical_terms_and_acronyms_are_protected(self):
        text = "DRDO HEMRL calibration sensor API uses JSON and SQLite."
        self.assertEqual(check_spelling(text), [])

    def test_valid_word_form_is_not_flagged_without_confusing_context(self):
        text = "Please form the report from the source document."
        self.assertEqual(check_spelling(text), [])

    def test_engine_integration_needs_no_training_profile(self):
        block = DocBlock(
            block_id="spelling-1",
            location="Page 1",
            text=(
                "The sensor recieved data from the measurment unit. "
                "Their is a fault."
            ),
        )

        findings = run_all_engines(
            [block],
            enabled_engines={"grammar_vocab"},
        )

        replacements = {
            (item.original.casefold(), (item.probable or "").casefold())
            for item in findings
        }

        self.assertIn(("recieved", "received"), replacements)
        self.assertIn(("measurment", "measurement"), replacements)

        self.assertTrue(
            any("their is" in item.original.casefold() for item in findings)
        )

    def test_scientific_units_and_measurements_are_protected(self):
        text = (
            "The temperature is 25°C and pressure is 2 MPa. "
            "The specimen length is 10 mm and load is 5 kN."
        )

        self.assertEqual(check_spelling(text), [])

    def test_common_scientific_and_engineering_terms_are_protected(self):
        text = (
            "The spectrometer measured calibration accuracy "
            "using a thermocouple and accelerometer."
        )

        self.assertEqual(check_spelling(text), [])

    def test_findings_preserve_exact_source_offsets(self):
        text = "The sensor recieved data."
        findings = check_spelling(text)

        finding = next(
            item for item in findings
            if item["original"].casefold() == "recieved"
        )

        self.assertEqual(
            text[finding["start"]:finding["end"]],
            finding["original"],
        )

    def test_legacy_grammar_checks_are_preserved(self):
        block = DocBlock(
            block_id="grammar-regression-1",
            location="Page 1",
            text="The the sensor works!!  Please inspect.",
        )

        findings = run_all_engines(
            [block],
            enabled_engines={"grammar_vocab"},
        )

        detected = {
            (item.original, item.probable, item.reason)
            for item in findings
        }

        self.assertTrue(
            any(
                original.casefold() == "the the"
                and (probable or "").casefold() == "the"
                and reason == "Duplicate consecutive word."
                for original, probable, reason in detected
            ),
            "Duplicate consecutive word check is missing.",
        )

        self.assertIn(
            ("!!", "!", "Repeated punctuation mark."),
            detected,
        )

        self.assertIn(
            ("  ", " ", "Multiple consecutive spaces."),
            detected,
        )


if __name__ == "__main__":
    unittest.main()
