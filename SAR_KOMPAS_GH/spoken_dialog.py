"""Lokale Bedienabsichten und flüchtiger Erinnerungsentwurf; keine Modellaufrufe."""
import re


NUMBERS = "null eins zwei drei vier fünf sechs sieben acht neun zehn elf zwölf dreizehn vierzehn fünfzehn sechzehn siebzehn achtzehn neunzehn zwanzig einundzwanzig zweiundzwanzig dreiundzwanzig".split()
NUMBER_VALUES = {word: i for i, word in enumerate(NUMBERS)}
YES = {"ja","ja bitte","ja gerne","genau","richtig","bestätigen","speichern", "gerne",
       "ja gern","ja bitte gerne","sehr gerne","jawohl","ja natürlich","natürlich","na klar","klar","okay","ok","in ordnung","ja das wäre schön"}
NO = {"nein","nein danke","lieber nicht","abbrechen","abbruch",
      "nein lieber nicht","nein jetzt nicht","jetzt nicht","nicht jetzt","eher nicht","nö","nee","danke nein","nein ich möchte nicht","nicht nötig","kein bedarf"}
END = {"gespräch beenden","das gespräch beenden","ich möchte aufhören","ich möchte jetzt aufhören","beende das gespräch","auf wiedersehen","tschüss",
       "tschüs","wiedersehen","auf wiederschauen","ciao","tschau","bis bald","bis später","bis morgen","ich muss jetzt gehen"}
STOPS = {"stopp","stop","halt","bitte stopp","stopp bitte"}
NAV = {"schritt vorwärts":"next","weiter":"next","nächster schritt":"next","schritt zurück":"prev","zurück":"prev","vorheriger schritt":"prev","wiederholen":"repeat","noch einmal":"repeat","nochmal":"repeat",
       "fertig":"next","erledigt":"next","geschafft":"next","und weiter":"next","mach weiter":"next","einen schritt zurück":"prev","noch mal":"repeat","wie war das":"repeat","was hast du gesagt":"repeat"}

def normal(text):
    return re.sub(r"[,!.?]+$", "", text.casefold().replace(",", "").strip()).strip()


END.update({"profil trennen","ich will nicht mehr sprechen","keine lust zu reden","keine lust auf unterhaltung","ich habe keine lust zu reden","ich habe keine lust auf unterhaltung", "lass mich in ruhe","geh weiter",
            "ich möchte nicht mehr sprechen","ich möchte nicht mehr reden","ich will nicht mehr reden"})

class SpokenDialog:
    def __init__(self):
        self.reset()

    def reset(self):
        self.waiting=None
        self.row=None
        self.body=""

    def turn(self,flow,text):
        key=normal(text).removeprefix("bitte ").removesuffix(" bitte")
        if self.waiting and key in NO:
            self.reset()
            return {"reply":"Abgebrochen."}
        if self.waiting=="confirm":
            if key not in YES:
                return {"reply":"Soll ich die Änderung übernehmen? Bitte mit Ja oder Nein antworten."}
            deleting=self.body is None
            flow.store.change_reminder(flow.session.profile_id,self.row["id"] if self.row else None,self.body,self.row["body"] if self.row else None)
            flow.session.clear()
            flow.invalidate()
            return {"reply":"Die Erinnerung wurde "+("gelöscht." if deleting else "gespeichert.")}
        if self.waiting=="body":
            self.body=text.strip()
            self.waiting="confirm"
            return {"reply":f"Soll ich die Erinnerung so speichern? {self.body}"}
        words=key.split()
        action=None
        if "erinnerung" in words and any(w in words for w in ("löschen","entfernen","lösche","entferne")):
            action="delete"
        elif "erinnerung" in words and any(w in words for w in ("ändern","bearbeiten","ändere","bearbeite")):
            action="edit"
        if action or self.waiting in ("delete","edit"):
            self.waiting=action or self.waiting
            rows=flow.store.reminders(flow.session.profile_id)
            if not rows:
                self.reset()
                return flow.reminder_list()
            if flow.listed is None:
                flow.listed=rows
            if rows!=flow.listed:
                self.reset()
                return flow.reminder_list()
            numbers=[int(w) if w.isdecimal() else NUMBER_VALUES[w] for w in words if w.isdecimal() or w in NUMBER_VALUES]
            if len(numbers)!=1 or not 1<=numbers[0]<=len(rows):
                return {"reply":"Welche Nummer aus der Liste? "+flow.enumerate_notes(rows)}
            self.row=rows[numbers[0]-1]
            if self.waiting=="edit":
                self.waiting="body"
                return {"reply":"Wie soll die Erinnerung jetzt lauten?"}
            self.waiting="confirm"
            self.body=None
            return {"reply":f"Soll ich diese Erinnerung löschen? {self.row['body']}"}
        create=re.fullmatch(
            r"(?:(?:kannst|könntest) du |ich (?:möchte|will) )?(?:mir )?(?:bitte )?"
            r"(?:noch |auch )?(?:eine )?(?:(?:neue|weitere|zweite|dritte) )?erinnerung"
            r"(?: (?:anlegen|erstellen|hinzufügen|speichern))?",key)
        direct=re.fullmatch(r"(?:bitte\s+)?erinnere mich\b(?: bitte)?(?: auch| noch)?(?: daran\b| an\b)?[, :]*(.*)",text.strip().rstrip(".!?"),re.I)
        if direct or create:
            body=direct[1].strip() if direct else ""
            self.waiting="body"
            return self.turn(flow,body) if body else {"reply":"Was soll ich mir als Erinnerung merken?"}
        if "erinnerungen" in words:
            return flow.reminder_list()
        return None
