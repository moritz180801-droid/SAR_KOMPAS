"""Alle Zugriffe auf Sitzung und gemeinsamen SQLite-Anschluss laufen unter lock."""
import base64
import json
import re
import threading
from pathlib import Path
from uuid import uuid4

from llm_client import MODEL_NAME, request_answer
from session import ChatSession
from interest_dialog import InterestDialog
from spoken_dialog import SpokenDialog, END, STOPS, YES, NO, NAV, NUMBERS
from speech import join_audio, speech_chunks, synthesize, transcribe

ROOT = Path(__file__).resolve().parent
GREETING = ("Hallo, hier ist KOMPAS, Ihr Unterhaltungsroboter. Mit wem spreche ich? Bitte nennen Sie Ihren vollständigen Namen so, wie er im Profil steht. "
            "Falls Sie nicht mit mir sprechen möchten, sagen Sie einfach „Auf Wiedersehen“ oder „Geh weiter“.")
MENU = "Was möchten Sie machen? Plaudern, Basteln oder Vorlesen?"
UNKNOWN = "Ich habe den Namen nicht eindeutig erkannt. Bitte nennen Sie Ihren gespeicherten Namen noch einmal."
HELP = "Der Name ist noch nicht eindeutig. Bitte unter Verwaltung ein Profil auswählen oder ein neues Profil anlegen."
CHOICES = {
    "chat": {"plaudern","reden","ich möchte plaudern","ich möchte lieber plaudern","lass uns plaudern","lass uns lieber plaudern", "ich möchte reden", "lass uns reden", "lass uns gerne reden",
             "unterhalten","ich möchte mich unterhalten","ich möchte mich gerne unterhalten","lass uns unterhalten","lass uns ein bisschen unterhalten",
             "ich würde gerne plaudern","ich würde gern plaudern","ich möchte gerne plaudern","ich möchte gern plaudern","gerne plaudern","lieber plaudern",
             "ein bisschen plaudern","lass uns ein bisschen plaudern","ein bisschen reden","ich möchte ein bisschen reden","ich würde gerne reden"},
    "read": {"vorlesen","etwas vorlesen","lies mir etwas vor","lies mir lieber etwas vor","ich möchte etwas vorgelesen bekommen","vorlesen lassen",
             "lies mir was vor","lies vor","lies mir bitte etwas vor","lies mir bitte was vor","kannst du mir etwas vorlesen","kannst du mir was vorlesen",
             "ich würde gerne etwas vorgelesen bekommen","ich möchte gerne etwas vorgelesen bekommen","gerne vorlesen","lieber vorlesen",
             "lies mir eine geschichte vor","erzähl mir eine geschichte","eine geschichte","ich möchte eine geschichte hören"},
    "craft": {"basteln","ich möchte basteln","ich möchte lieber basteln","ich will basteln","lass uns basteln","lass uns lieber basteln","weihnachtsstern basteln","aktivität starten","ich möchte einen weihnachtsstern basteln",
              "ich würde gerne basteln","ich würde gern basteln","ich möchte gerne basteln","ich möchte gern basteln","gerne basteln","lieber basteln",
              "lass uns etwas basteln","lass uns was basteln","einen stern basteln"},
    "menu": {"ich will etwas anderes tun","lass uns etwas anderes tun","was könnte ich stattdessen tun","was kann ich stattdessen tun","ich will nicht mehr vorgelesen bekommen","ich will nicht mehr plaudern","ich will nicht mehr plauder","ich möchte nicht mehr vorgelesen bekommen","ich möchte nicht mehr plaudern","menü","auswahl","aktivität wechseln","aktivität beenden","etwas anderes","ich möchte etwas anderes machen","basteln beenden","ich möchte nicht mehr basteln","ich will nicht mehr basteln","vorlesen beenden","plaudern beenden",
             "was gibt es noch","was kann ich machen","was können wir machen","was können wir noch machen","was anderes","etwas anderes machen",
             "ich möchte was anderes machen","zurück zur auswahl","zur auswahl","hauptmenü",
             "zurück zum menü","zum menü","ins menü","andere aktivität","eine andere aktivität","ich möchte eine andere aktivität",
             "lass uns etwas anderes machen","lass uns was anderes machen","was anderes machen","das reicht","das reicht jetzt","genug für heute"},
}
PLAUDER_PROMPT = """Beginne offen.
    Wenn die Person nach Beschäftigung sucht oder selbst Lust auf Geschichten
    oder Handarbeit äußert, biete ihr die Aktivitäten "Vorlesen" und "Basteln" an. 
    Bei „Vorlesen“ kann sie ein Buch wählen. Bei „Basteln“ kann sie
    einen Weihnachtsstern aus Papier gestalten. Nenne das passende Befehlswort,
    damit die Person die Einladung annehmen kann.
    Bei einer konkreten Gesprächsfrage antworte zuerst darauf. Bei Ablehnung
    oder Themenwechsel führe das Gespräch ohne erneutes Angebot fort.
    Wenn es zum Gesprächsthema passt, bringe einen kurzen interessanten Fakt ein,
    etwa mit „Wusstest du schon, dass …?“."""

HELP_KEYS = {"hilfe","befehle","was kann ich sagen","welche befehle gibt es","was kannst du","was kannst du alles","ich brauche hilfe"}
# Anrede: übliche Formulierungen und häufige Fehltranskriptionen der Spracherkennung.
ADDRESS = {
    "Sie": re.compile(r"(?:bitte )?(?:sieze|siez'?|siezen|sie ze|sie se|siege|siehe|sieh se|siezen sie) mich(?: bitte)?|(?:bitte )?(?:mich )?siezen|"
                      r"(?:können|könnten|wollen) wir uns (?:bitte )?siezen|wir können uns (?:gerne |ruhig )?siezen|ich möchte (?:lieber |bitte )?gesiezt werden|"
                      r"sprich mich (?:bitte )?(?:mit sie|förmlich) an|(?:bitte )?(?:per|mit) sie(?: bitte)?|(?:bitte )?förmlich(?: bitte)?|"
                      r"ich möchte (?:lieber |bitte )?mit sie angesprochen werden"),
    "Du": re.compile(r"(?:bitte )?(?:duze|duz'?|duzen|du ze|duse|dusche|tuze) mich(?: bitte)?|(?:bitte )?(?:mich )?duzen|"
                     r"(?:können|könnten|wollen) wir uns (?:bitte )?duzen|wir können uns (?:gerne |ruhig )?duzen|ich möchte (?:lieber |bitte )?geduzt werden|"
                     r"du (?:kannst|darfst) mich (?:gerne |ruhig )?duzen|sprich mich (?:bitte )?(?:mit du|locker) an|(?:bitte )?(?:per|mit) du(?: bitte)?|"
                     r"ich möchte (?:lieber |bitte )?mit du angesprochen werden"),
}
BOOK_MENU = "Welches Buch soll ich vorlesen? Option Eins: Der kleine Prinz. Option Zwei: Das fliegende Klassenzimmer."
RATE = re.compile(r"(?:(?:kannst|könntest) du (?:bitte )?)?(?:(?:sprich|rede) (?:bitte )?)?(?:etwas |ein bisschen |ein wenig |noch )?"
                  r"(langsamer|schneller)(?: sprechen| reden)?")


def key_for_choice(text):
    return text.casefold().strip(" .!?,").removeprefix("bitte ").removesuffix(" bitte")


class Expired(ValueError):
    pass


class Workflow:
    def __init__(self, store, client):
        self.store = store
        self.client = client
        self.lock = threading.RLock()
        self.session = None
        self.spoken = SpokenDialog()
        self.interests = InterestDialog()
        self.phase = None
        self.name_attempts = 0
        self.books = json.loads((ROOT/"readings.json").read_text(encoding="utf-8-sig"))["passages"]
        self.book = None
        self.section = 0
        self.ticket = uuid4().hex
        self.activity = None
        self.listed = None
        self.step = 0
        self.catalog = json.loads((ROOT / "activities.json").read_text(encoding="utf-8"))

    def invalidate(self):
        self.spoken.reset()
        self.interests.reset()
        self.ticket = uuid4().hex

    def snapshot(self):
        activity = None
        if self.activity:
            entry = self.catalog[self.activity]
            activity = dict(title=entry["title"],materials=entry["materials"],
                            index=self.step,total=len(entry["steps"]),**entry["steps"][self.step])
        switches=sorted(set().union(*CHOICES.values())) if self.phase in {"chat","craft","read","menu"} else []
        return dict(ticket=self.ticket,phase=self.phase,greeting=GREETING,interestPending=bool(self.interests.operation),menu=self.menu() if self.phase=="menu" else None,
                    switches=switches,exitCommands=sorted(END | STOPS | {"profil trennen"}),profiles=self.store.list_profiles(),settings=dict(rate=self.session.profile()["rate"] if self.session else 1),
                    profile=self.session.profile() if self.session else None,activity=activity,
                    books=[book["title"] for book in self.books] if self.phase=="read" else [],
                    reading=dict(title=self.book["title"],author=self.book["author"],cover=self.book["cover"],
                                 index=self.section,total=len(self.book["sections"])) if self.phase=="read" and self.book else None,
                    reminders=self.store.reminders(self.session.profile_id) if self.session else [])

    def check(self, ticket):
        if self.ticket != ticket:
            raise Expired("Vorgang beendet.")

    def casual(self):
        return bool(self.session and self.session.profile()["address"]=="Du")

    def menu(self):
        return MENU.replace("möchten Sie","möchtest du") if self.casual() else MENU

    def offer_question(self):
        return "Möchtest du deine offenen Erinnerungen hören?" if self.casual() else "Möchten Sie Ihre offenen Erinnerungen hören?"

    def enumerate_notes(self,rows):
        lines = []
        for n, row in enumerate(rows, 1):
            number = NUMBERS[n] if n < len(NUMBERS) else str(n)
            lines.append(f"Erinnerung Nummer {number}: {row['body']}.")
        return " ".join(lines)

    def reminder_list(self):
        self.listed=self.store.reminders(self.session.profile_id)
        if self.phase!="deletion":
            self.after_reminders=self.phase if self.phase in {"chat","craft","read"} else "menu"
        if not self.listed:
            self.phase=self.after_reminders
            return {"reply":"Es sind keine Erinnerungen gespeichert."+(" "+self.menu() if self.phase=="menu" else "")}
        self.phase="deletion"
        return {"reply":self.enumerate_notes(self.listed)+" Soll ich eine Erinnerung löschen?"}

    def help(self):
        extra={"craft":"Beim Basteln: Weiter, Zurück oder Wiederholen. ",
               "read":"Beim Vorlesen: Weiter, Wiederholen oder Vorlesen beenden. ",
               }.get(self.phase,"")
        start="Du kannst zum Beispiel sagen: " if self.casual() else "Sie können zum Beispiel sagen: "
        return (start+extra+"Plaudern, Basteln oder Vorlesen. Meine Erinnerungen oder Erinnere mich an … "
                "Meine Interessen. Sprich langsamer oder Sprich schneller. Duze mich oder Sieze mich. "
                "Zurück zur Auswahl wechselt die Aktivität. Tschüss beendet das Gespräch.")

    def not_understood(self):
        """Rückmeldung bei leerer Erkennung; der Dialogzustand bleibt unverändert."""
        casual=self.casual()
        prefix="Ich habe dich leider nicht verstanden. " if casual else "Ich habe Sie leider nicht verstanden. "
        waiting=self.spoken.waiting
        if self.phase=="name":
            step="Bitte nennen Sie Ihren vollständigen Namen so, wie er im Profil steht."
        elif waiting=="confirm":
            step="Soll ich die Änderung übernehmen? Bitte mit Ja oder Nein antworten."
        elif waiting=="body":
            step="Was soll ich mir als Erinnerung merken?"
        elif waiting in ("delete","edit"):
            step="Welche Nummer aus der Liste? "+self.enumerate_notes(self.store.reminders(self.session.profile_id))
        elif self.interests.operation:
            step=self.interests.question() if self.interests.value else "Welches Interesse soll ich "+("hinzufügen?" if self.interests.operation=="add" else "entfernen?")
        elif self.phase=="offer":
            step=self.offer_question()
        elif self.phase=="deletion":
            step="Soll ich eine Erinnerung löschen?"
        elif self.phase=="craft":
            step="Sag Weiter, Zurück oder Wiederholen." if casual else "Sagen Sie Weiter, Zurück oder Wiederholen."
        elif self.phase=="read":
            last=self.book and self.section+1==len(self.book["sections"])
            step=BOOK_MENU if not self.book else "Weiter, wiederholen oder Vorlesen beenden?" if last else "Soll ich weiterlesen?"
        elif self.phase=="chat":
            step="Kannst du das bitte noch einmal sagen?" if casual else "Können Sie das bitte noch einmal sagen?"
        else:
            step=self.menu()
        return prefix+step

    def address_form(self,key):
        return next((form for form,pattern in ADDRESS.items() if pattern.fullmatch(key)),None)

    def change_address(self,address):
        if self.session.profile()["address"]==address:
            return "Ich duze dich bereits." if address=="Du" else "Ich sieze Sie bereits."
        self.store.set_address(self.session.profile_id,address)
        self.session.clear()
        self.invalidate()
        return "Ich duze dich ab jetzt." if address=="Du" else "Ich sieze Sie ab jetzt."

    def change_rate(self,key):
        # Das Tempo gehört zum verbundenen Profil (Tabelle details).
        rates=[0.75,1,1.25,1.5]
        faster=RATE.fullmatch(key)[1]=="schneller"
        old=rates.index(self.session.profile()["rate"])
        new=max(0,min(3,old+(1 if faster else -1)))
        if new==old:
            return "Schneller geht es leider nicht." if faster else "Langsamer geht es leider nicht."
        self.store.set_rate(self.session.profile_id,rates[new])
        self.session.clear()
        return "Ich spreche jetzt schneller." if faster else "Ich spreche jetzt langsamer."

    def instruction(self):
        item=self.snapshot()["activity"]
        return f"Schritt {item['index']+1} von {item['total']}. {item['text']}"

    def read_turn(self,key):
        menu=BOOK_MENU
        if key in NO or key=="beenden":
            self.book=None
            self.phase="menu"
            return {"reply":self.menu()}
        selected=next((book for book in self.books if key in book["aliases"]),None)
        if selected:
            self.book=selected
            self.section=0
        elif not self.book:
            return {"reply":menu,"repeatQuestion":menu}
        elif key in YES or key in {"weiter","weiterlesen","weiter lesen","lies weiter","mach weiter","nächster abschnitt"}:
            if self.section+1==len(self.book["sections"]):
                self.phase="menu"
                self.book=None
                return {"reply":self.menu()}
            self.section+=1
        elif key not in {"wiederholen","noch einmal","nochmal","noch mal","wie war das","was hast du gesagt","noch einmal vorlesen"}:
            return {"reply":"Weiterlesen, wiederholen oder beenden?"}
        final=self.section+1==len(self.book["sections"])
        question="Das war der letzte Abschnitt. Mit Wiederholen ist er noch einmal zu hören. Mit Weiter geht es zur Auswahl." if final else "Soll ich weiterlesen?"
        intro=f'{self.book["title"]}, von {self.book["author"]}. ' if selected else ""
        return {"reply":intro+self.book["sections"][self.section]+" "+question,"repeatQuestion":question}

    def guided_turn(self,text):
        key=" ".join(text.casefold().strip(" .!?,").replace(",","").split())
        key=key.removeprefix("bitte ").removesuffix(" bitte")
        if key in END | STOPS or key=="profil trennen":
            self.action("disconnect",{"ticket":self.ticket})
            return {"effect":"disconnect","reply":"Auf Wiedersehen."}
        if self.phase=="name":
            name=re.sub(r"^(?:(?:hallo|guten tag|guten morgen|guten abend|hey|hi)\s+)?(?:(?:ich bin|ich heiße|mein name ist|hier ist die|hier ist der|hier ist|hier spricht|mein name lautet)\s+)?","",key)
            name=re.sub(r"\s+(?:hier|am apparat)$","",name).strip()
            matches=[p for p in self.store.list_profiles() if " ".join(p["display_name"].casefold().split())==name]
            if not matches and len(name.split())==1:
                matches=[p for p in self.store.list_profiles() if p["display_name"].split()[0].casefold()==name]
            if len(matches)==1:
                self.action("connect",{"ticket":self.ticket,"id":matches[0]["id"]})
                return {"reply":"Hallo "+matches[0]["display_name"]+". "+self.offer_question()}
            self.name_attempts+=1
            return {"reply":HELP if self.name_attempts>=3 else UNKNOWN}
        selection=next((mode for mode,phrases in CHOICES.items() if key in phrases),None)
        if selection=="craft" and self.phase=="craft":
            return {"effect":"wait"}
        if selection:
            self.invalidate()
            self.activity=None
            self.book=None
            self.phase=selection
            if selection=="chat":
                question="Worüber möchtest du heute gerne sprechen?" if self.casual() else "Worüber würden Sie heute gerne sprechen?"
                self.session.remember_exchange(text,question)
                return {"reply":question}
            if selection=="craft":
                self.activity="Weihnachtsstern"
                self.step=0
                return {"reply":self.instruction()}
            if selection=="menu":
                return {"reply":self.menu()}
        if self.phase=="craft":
            if self.address_form(key):
                return {"reply":self.change_address(self.address_form(key))}
            if key in HELP_KEYS:
                return {"reply":self.help()}
            if RATE.fullmatch(key):
                return {"reply":self.change_rate(key)}
            if key not in NAV or NAV[key]=="prev" and self.step==0:
                return {"effect":"wait"}
            result=self.action(NAV[key],{"ticket":self.ticket})
            return {"reply":self.instruction() if self.activity else result.get("completion",self.menu())}
        if self.phase=="deletion" and not self.spoken.waiting:
            if key in NO:
                self.phase=self.after_reminders
                return {"reply":self.menu() if self.phase=="menu" else "In Ordnung."}
            if key in YES:
                self.spoken.waiting="delete"
                return {"reply":"Welche Nummer soll ich löschen?"}
        note=self.spoken.turn(self,text)
        if note:
            if self.phase=="deletion" and not self.spoken.waiting and self.listed!=self.store.reminders(self.session.profile_id):
                note["reply"]+=" "+self.reminder_list()["reply"]
            return note
        if key in HELP_KEYS:
            return {"reply":self.help()}
        if RATE.fullmatch(key):
            return {"reply":self.change_rate(key)}
        if self.address_form(key):
            return {"reply":self.change_address(self.address_form(key))}
        if self.phase=="offer":
            if key not in YES|NO|{"gerne"}:
                return {"reply":self.offer_question()+" Bitte mit Ja oder Nein antworten."}
            self.invalidate()
            if key in NO:
                self.phase="menu"
                return {"reply":self.menu()}
            return self.reminder_list()
        if self.phase=="read":
            return self.read_turn(key)
        if self.phase=="chat":
            if re.search(r"\b(?:anrede ändern|anrede wechseln|duzen|siezen)\b",key):
                return {"reply":"Die Befehle für die Anrede lauten: Duze mich oder Sieze mich."}
            return {"effect":"chat"}
        if self.phase=="deletion":
            return {"reply":"Soll ich eine Erinnerung löschen?"}
        return {"reply":self.menu()}

    def action(self, op, d):
        with self.lock:
            if op == "open":
                self.phase=None
                self.session = self.activity = None
                self.invalidate()
                return self.snapshot()
            self.check(d["ticket"])
            if op == "modelHistory":
                return {"models": self.store.reported_models()}
            pid = self.session.profile_id if self.session else None
            if op == "assistantStart":
                self.session=self.activity=None
                self.phase="name"
                self.listed=None
                self.name_attempts=0
                self.invalidate()
            elif op=="reminderList" and pid:
                outcome=self.reminder_list()
                return {"state":self.snapshot(),**outcome}
            elif op=="voiceTurn" and (pid or self.phase=="name"):
                text=d["text"]
                reply=None
                # Nur eine leere Erkennung gilt als „nicht verstanden“.
                unclear=not text.strip(" .!?,…")
                if unclear:
                    reply=self.not_understood()
                elif pid and self.phase!="craft" and not self.spoken.waiting and key_for_choice(text) not in set().union(*CHOICES.values()):
                    reply=self.interests.turn(self,text)
                if reply is not None:
                    if self.phase=="offer" and not self.interests.operation and not unclear:
                        reply+=" "+self.offer_question()
                    outcome={"reply":reply}
                else:
                    outcome=self.guided_turn(text)
                # Nur geführte Rückfragen bei Schweigen erneut stellen.
                if outcome.get("effect") is None and self.phase!="craft":
                    reply=outcome.get("reply","")
                    question=re.search(r"(?:^|[.!?]\s+)([^.!?]{1,160}\?)$",reply)
                    if question:
                        outcome.setdefault("repeatQuestion",question[1])
                    elif self.phase=="menu" and reply.endswith(self.menu()):
                        outcome["repeatQuestion"]=self.menu()
                return {"state":self.snapshot(),**outcome}
            elif op == "profile":
                self.store.save_profile(d.get("id"),d)
                self.invalidate()
                if pid and pid == d.get("id"):
                    self.session.clear()
            elif op == "inspect":
                return self.store.get_profile(d["id"])
            elif op == "deleteProfile":
                self.store.delete_profile(d["id"])
                self.invalidate()
                if pid == d["id"]:
                    self.session = self.activity = None
                    self.phase=None
            elif op in ("connect","disconnect"):
                self.listed=None
                self.phase="offer" if op=="connect" else None
                self.session = ChatSession(self.store,d["id"]) if op == "connect" else None
                self.activity = None
                self.invalidate()
            elif op == "stop":
                if self.phase=="name":
                    self.phase=None
                self.invalidate()
            elif not pid:
                raise ValueError("Bitte zuerst ein Profil verbinden.")
            elif op in ("next","prev","repeat") and self.activity:
                self.invalidate()
                if op=="next" and self.step==len(self.catalog[self.activity]["steps"])-1:
                    completed=self.catalog[self.activity]["completion"]
                    self.activity = None
                    if self.phase:
                        self.phase="menu"
                    if completed:
                        return dict(self.snapshot(),completion=completed+" "+self.menu())
                else:
                    last = len(self.catalog[self.activity]["steps"])-1
                    self.step = max(0,min(last,self.step+{"next":1,"prev":-1,"repeat":0}[op]))
            elif op in ("saveReminder","deleteReminder"):
                self.store.change_reminder(pid,d.get("id"),d.get("body") if op=="saveReminder" else None,d.get("expected"))
                self.session.clear()
                self.invalidate()
            else:
                raise ValueError("Aktion derzeit nicht verfügbar.")
            return self.snapshot()

    def external(self, op, d):
        ticket = d["ticket"]
        with self.lock:
            self.check(ticket)
            if not self.session and not (op=="audio" and d.get("text")=="Auf Wiedersehen.") and not (self.phase=="name" and (op=="transcribe" or op=="audio" and d.get("text") in (GREETING,UNKNOWN,HELP))):
                raise ValueError("Bitte ein Profil verbinden.")
            if op == "answer":
                text = d["text"].strip()
                if not text:
                    raise ValueError("Bitte Text eingeben.")
                messages = self.session.messages_for(text)
                if self.phase!="chat":
                    raise ValueError("Bitte zuerst Plaudern auswählen.")
                messages[0]["content"]+= "\n\n" + PLAUDER_PROMPT

        client = self.client()
        if op == "answer":
            answer, reported_model = request_answer(client,messages)
            with self.lock:
                self.store.record_model(MODEL_NAME, reported_model)
            # Freier Dialog führt keine Schreiboperation aus.
            if re.search(r"\b(?:das (?:ist|habe ich)|ich habe (?:es|das)|die erinnerung (?:ist|wurde)) "
                         r"(?:für (?:dich|sie) )?(?:notiert|gespeichert|eingetragen)\b",answer,re.I):
                answer="Eine Erinnerung lässt sich mit dem Befehl „Erinnere mich an“ und dem gewünschten Text anlegen."
            result = dict(text=answer,model=reported_model or MODEL_NAME)
        elif op == "transcribe":
            if d["mime"]!="audio/wav":
                raise ValueError("Nur WAV-Aufnahmen werden unterstützt.")
            result = dict(text=transcribe(client,base64.b64decode(d["audio"],validate=True)))
        else:
            parts = []
            for chunk in speech_chunks(d["text"]):
                with self.lock:
                    self.check(ticket)
                parts.append(synthesize(client,chunk))
            audio = join_audio(parts)
            result = dict(audio=base64.b64encode(audio).decode("ascii"))
        with self.lock:
            self.check(ticket)
            if op == "answer":
                self.session.remember_exchange(text,answer)
            return result

