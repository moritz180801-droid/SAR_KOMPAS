"""Explizite Profilbefehle; ein unbestätigter Begriff bleibt nur im Speicher."""
import re

from spoken_dialog import END, STOPS, YES, NO, normal


class InterestDialog:
    def __init__(self):
        self.reset()

    def reset(self):
        self.operation = None
        self.value = ""

    def turn(self, flow, text):
        key = normal(text).removeprefix("bitte ").removesuffix(" bitte")
        phrase = re.sub(r"^bitte\s+|\s+bitte$", "", text.strip(" .!?"), flags=re.I)
        if key in END | STOPS | {"profil trennen"}:
            return None
        if key in {"welche interessen sind für mich gespeichert", "welche interessen habe ich",
                   "meine interessen", "meine interessen vorlesen", "interessen anzeigen"}:
            self.reset()
            items = flow.session.profile()["interests"]
            return "Gespeicherte Interessen: " + ", ".join(items) + "." if items else "Es sind keine Interessen gespeichert."

        direct = re.fullmatch(r"entferne\s+(.+?)\s+aus meinen interessen", phrase, re.I)
        remember = re.fullmatch(r"merke dir[,]?\s+(.+)", phrase, re.I)
        start_add = key in {"interesse hinzufügen", "ein interesse hinzufügen", "ich möchte ein interesse hinzufügen"}
        start_remove = key in {"interesse entfernen", "ein interesse entfernen", "ich möchte ein interesse entfernen"}
        if direct or remember or start_add or start_remove:
            self.operation = "remove" if direct or start_remove else "add"
            self.value = direct[1].strip() if direct else ""
            if remember:
                # Nur bekannte Formulierungen in einen Begriff übersetzen. Sonst nachfragen.
                known = {"male":"Malen", "lese":"Lesen", "bastle":"Basteln", "bastele":"Basteln",
                         "singe":"Singen", "koche":"Kochen", "wandere":"Wandern", "schwimme":"Schwimmen"}
                verb = re.fullmatch(r"dass ich gern(?:e)? (\w+)", remember[1], re.I)
                term = re.fullmatch(r"(.+?) als (?:mein )?interesse", remember[1], re.I)
                self.value = known.get(verb[1].casefold(), "") if verb else term[1].strip() if term else ""
        elif self.operation is None:
            return None
        elif key in NO:
            self.reset()
            return "Abgebrochen. Die Interessen bleiben unverändert."
        elif self.value and key in YES:
            value = self.value
            adding = self.operation == "add"
            changed = flow.session.add_interest(value) if adding else flow.session.remove_interest(value)
            self.reset()
            if changed:
                # Alte Antworten mit überholtem Profilkontext verwerfen.
                flow.invalidate()
                return f"Das Interesse {value} wurde " + ("gespeichert." if adding else "entfernt.")
            return f"{value} ist bereits gespeichert." if adding else f"{value} ist nicht gespeichert."
        else:
            correction = re.fullmatch(r"(?:nein[, ]+lieber|doch lieber|lieber)\s+(.+)", phrase, re.I)
            if correction:
                self.value = correction[1].strip()
            elif not self.value and key not in YES:
                self.value = phrase
            elif self.value:
                return self.question() + " Für eine Korrektur: Nein, lieber …"
        if not self.value:
            return "Welches Interesse soll ich " + ("hinzufügen?" if self.operation == "add" else "entfernen?")
        existing = flow.session.profile()["interests"]
        match = next((v for v in existing if v.casefold() == self.value.casefold()), None)
        if self.operation == "add" and match is not None:
            self.reset()
            return f"{match} ist bereits gespeichert."
        if self.operation == "remove" and match is None:
            value = self.value
            self.reset()
            return f"{value} ist nicht als Interesse gespeichert."
        if match is not None:
            self.value = match
        return self.question()

    def question(self):
        if self.operation == "add":
            return f"Soll ich „{self.value}“ als Interesse im Profil speichern?"
        return f"Soll ich „{self.value}“ aus dem Profil entfernen?"
