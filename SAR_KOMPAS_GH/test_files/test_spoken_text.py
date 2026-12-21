import unittest
from speech import speech_chunks, spoken_text


class SpokenTextTests(unittest.TestCase):
    def test_craft_progress_is_spoken_as_cardinals(self):
        self.assertEqual(spoken_text("Schritt 2 von 8. Falten."),"Schritt zwei von acht. Falten.")

    def test_book_dialogue_and_pauses(self):
        self.assertEqual(spoken_text("»Wohin nun?«, fragte sie. «Schnee» – im August; wirklich…"),
                         "Wohin nun? fragte sie. Schnee, im August, wirklich.")

    def test_reminder_dates_are_spoken_without_digit_separators(self):
        self.assertEqual(spoken_text("Für den 03.12.2026 um 15:30 Uhr speichern?"),
                         "Für den dritten Dezember zweitausendsechsundzwanzig um fünfzehn Uhr dreißig speichern?")
        self.assertEqual(spoken_text("3.12.2026, 15:00:00"),
                         "dritter Dezember zweitausendsechsundzwanzig um fünfzehn Uhr")
        self.assertEqual(spoken_text("am 2026-12-21"), "am einundzwanzigsten Dezember zweitausendsechsundzwanzig")
        self.assertEqual(spoken_text("31.02.2026"), "31.02.2026")

    def test_users_example_preserves_instructions(self):
        text = '* **Reinige das Glas**: Stelle sicher, dass das Glas sauber ist.\n* **Lasse die Farbe trocknen**: Warte vor der Benutzung.'
        self.assertEqual(' '.join(speech_chunks(text)), 'Reinige das Glas: Stelle sicher, dass das Glas sauber ist. Lasse die Farbe trocknen: Warte vor der Benutzung.')

    def test_escaped_emphasis_and_lists(self):
        self.assertEqual(spoken_text(r'\*\*Wichtig\*\*'), 'Wichtig')
        self.assertEqual(spoken_text('## Schritte\n1. Zuerst reinigen.\n2. Danach malen.'), 'Schritte\nZuerst reinigen.\nDanach malen.')

    def test_numbers_negation_and_hyphens_preserved(self):
        text = 'Nicht erhitzen. Warte 1.5 Stunden bei 20–25 Grad. Acryl-Farben verwenden.'
        self.assertEqual(spoken_text(text), text)

    def test_link_keeps_readable_label(self):
        self.assertEqual(spoken_text('Lies [die Anleitung](https://example.org).'), 'Lies die Anleitung.')
