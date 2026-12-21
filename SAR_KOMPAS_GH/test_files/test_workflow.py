import json
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from storage import WebStore
from workflow import Expired, Workflow


class WebTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name)/"copy.sqlite3"
        self.store=WebStore(self.path)
        self.addCleanup(self.store.close)
        self.pid=self.store.save_profile(None,{"display_name":"Testperson A","interests":[]})
        self.other=self.store.save_profile(None,{"display_name":"Testperson B","interests":[]})
        self.flow = Workflow(self.store,lambda:object())
        self.action("connect",id=self.pid)

    def action(self,op,**d):
        return self.flow.action(op,dict(ticket=self.flow.ticket,**d))

    def test_explicit_interests_and_correction_in_chat(self):
        def say(text):
            return self.action("voiceTurn",text=text)
        name=self.store.get_profile(self.pid)["display_name"]
        self.action("assistantStart")
        say(name)
        say("Nein")
        say("Plaudern")
        before=self.flow.session.profile()["interests"]
        self.assertEqual(say("Meine Tochter malt gerne.")["effect"],"chat")
        self.assertEqual(say("Früher habe ich viel gemalt.")["effect"],"chat")
        self.assertIn("„Malen“",say("Merke dir, dass ich gerne male.")["reply"])
        self.assertIn("„Aquarellmalerei“",say("Nein, lieber Aquarellmalerei.")["reply"])
        self.assertEqual(self.flow.session.profile()["interests"],before)
        self.assertTrue(self.flow.session.history)
        result=say("Ja, bitte.")
        self.assertEqual(result["state"]["phase"],"chat")
        self.assertFalse(self.flow.session.history)
        self.assertIn("Aquarellmalerei",say("Welche Interessen sind für mich gespeichert?")["reply"])
        self.assertIn("bereits",say("Merke dir Aquarellmalerei als Interesse")["reply"])
        say("Entferne Aquarellmalerei aus meinen Interessen")
        say("Nein")
        self.assertIn("Aquarellmalerei",self.flow.session.profile()["interests"])
        say("Interesse entfernen")
        say("Aquarellmalerei")
        self.assertIn("entfernt",say("Ja")["reply"])
        self.assertEqual(self.flow.session.profile()["interests"],before)

    def test_interest_confirmation_survives_neither_stop_nor_switch(self):
        def say(text):
            return self.action("voiceTurn",text=text)
        for op,params in [("stop",{}),("connect",{"id":self.other})]:
            say("Ich möchte ein Interesse hinzufügen.")
            say("Origami")
            self.action(op,**params)
            say("Ja")
            for pid in (self.other,self.pid):
                self.assertNotIn("Origami",self.store.get_profile(pid)["interests"])

    def say(self,text):
        return self.action("voiceTurn",text=text)

    def test_second_note_after_list_persists(self):
        self.say("Plaudern")
        self.say("Erinnere mich an Kaffee kaufen")
        self.say("Ja")
        self.say("Meine Erinnerungen")
        self.assertIn("merken",self.say("Kannst du mir noch eine Erinnerung erstellen?")["reply"])
        self.say("Enkel anrufen")
        self.assertEqual(self.store.get_profile(self.pid)["reminders"],["Kaffee kaufen"])
        result=self.say("Ja")
        self.assertIn("Erinnerung Nummer zwei: Enkel anrufen",result["reply"])
        reopened=WebStore(self.path)
        self.addCleanup(reopened.close)
        self.assertEqual(reopened.get_profile(self.pid)["reminders"],["Kaffee kaufen","Enkel anrufen"])

    def test_free_chat_does_not_confirm_a_write(self):
        self.say("Plaudern")
        with patch("workflow.request_answer",return_value=("Das ist notiert.","test")):
            result=self.flow.external("answer",dict(ticket=self.flow.ticket,text="Kaffee kaufen"))
        self.assertIn("Erinnere mich an",result["text"])
        self.assertEqual(self.store.reminders(self.pid),[])

    def test_notes_and_restart(self):
        self.say("Nein")
        self.say("Erinnere mich an Kaffee kaufen")
        self.assertFalse(self.store.reminders(self.pid))
        self.say("Ja")
        self.say("Erinnerung Nummer eins ändern")
        self.say("Enkel anrufen")
        self.say("Ja")
        self.say("Sprich langsamer")
        self.say("Interesse hinzufügen")
        self.say("Malen")
        self.say("Ja")
        reopened=WebStore(self.path)
        self.addCleanup(reopened.close)
        p=reopened.get_profile(self.pid)
        self.assertEqual((p["rate"],p["reminders"],p["interests"]),(.75,["Enkel anrufen"],["Malen"]))
        self.assertEqual(reopened.reminders(self.other),[])
        self.action("connect",id=self.pid)
        self.assertIn("Erinnerung Nummer eins: Enkel anrufen",self.say("Ja")["reply"])
        self.say("Ja")
        self.say("eins")
        self.say("Ja")
        self.assertEqual(self.flow.phase,"menu")
        self.assertEqual(reopened.reminders(self.pid),[])

    def test_decline_before_identification(self):
        for phrase in ("Auf Wiedersehen","Geh weiter","Gespräch beenden"):
            initial=self.action("assistantStart")
            self.assertIn("geh weiter",initial["exitCommands"])
            self.assertIn("Geh weiter",initial["greeting"])
            result=self.say(phrase)
            self.assertEqual(result["effect"],"disconnect")
            self.assertIsNone(result["state"]["phase"])
            self.assertIsNone(result["state"]["profile"])

    def test_read_both_excerpts(self):
        for number,total in [("eins",5),("zwei",6)]:
            self.say("Vorlesen")
            self.assertIsNone(self.say("unbekannt")["state"]["reading"])
            result=self.say(number)
            for i in range(total):
                reading=result["state"]["reading"]
                self.assertEqual((reading["index"],reading["total"]),(i,total))
                self.assertEqual(self.say("Wiederholen")["state"]["reading"],reading)
                result=self.say("Weiter")
            self.assertIsNone(result["state"]["reading"])
            self.assertEqual(result["state"]["phase"],"menu")

    def test_address_change_in_chat(self):
        self.say("Plaudern")
        self.assertIn("Duze mich",self.say("Wie kann ich die Anrede ändern?")["reply"])
        self.assertEqual(self.say("Duze mich bitte")["state"]["profile"]["address"],"Du")
        self.assertEqual(self.say("Können wir uns duzen?")["reply"],"Ich duze dich bereits.")
        reopened=WebStore(self.path)
        self.addCleanup(reopened.close)
        self.assertEqual(reopened.get_profile(self.pid)["address"],"Du")
        self.assertEqual(self.say("Sieze mich")["state"]["profile"]["address"],"Sie")
        self.assertEqual(self.flow.session.history,[])

    def test_address_variants_and_mistranscriptions_in_every_activity(self):
        for text,form in [("Sieze mich.","Sie"),("Siez mich!","Sie"),("Siege mich","Sie"),("Bitte siezen","Sie"),
                          ("Sprich mich bitte mit Sie an","Sie"),("Duze mich","Du"),("Du kannst mich ruhig duzen","Du"),
                          ("Dusche mich","Du"),("Wir können uns gerne siezen","Sie")]:
            for activity in ("Plaudern","Basteln","Vorlesen"):
                self.say(activity)
                self.assertEqual(self.say(text)["state"]["profile"]["address"],form,(text,activity))

    def test_voice_settings_survive_restart_of_web_store(self):
        self.say("Plaudern")
        self.say("Sprich bitte langsamer")
        self.say("Duze mich")
        self.store.close()
        store=WebStore(self.path)
        self.addCleanup(store.close)
        flow=Workflow(store,lambda:object())
        flow.action("open",{})
        state=flow.action("connect",{"ticket":flow.ticket,"id":self.pid})
        self.assertEqual((state["profile"]["address"],state["settings"]["rate"]),("Du",.75))
        self.assertEqual(store.get_profile(self.other)["address"],"Sie")

    def test_empty_input_repeats_current_question_without_changing_state(self):
        reply=self.say("")
        self.assertEqual(reply["reply"],"Ich habe Sie leider nicht verstanden. Möchten Sie Ihre offenen Erinnerungen hören?")
        self.assertEqual((reply["state"]["phase"],reply["repeatQuestion"]),("offer","Möchten Sie Ihre offenen Erinnerungen hören?"))
        self.say("Nein")
        self.assertTrue(self.say("")["reply"].endswith("Plaudern, Basteln oder Vorlesen?"))
        self.say("Basteln")
        result=self.say(" . ")
        self.assertEqual((result["state"]["activity"]["index"],result["reply"]),(0,"Ich habe Sie leider nicht verstanden. Sagen Sie Weiter, Zurück oder Wiederholen."))
        self.say("Plaudern")
        self.say("Erinnere mich an Brot")
        self.assertEqual(self.say("Ja")["reply"],"Die Erinnerung wurde gespeichert.")
        self.assertEqual(self.say("")["reply"],"Ich habe Sie leider nicht verstanden. Können Sie das bitte noch einmal sagen?")

    def test_empty_name_asks_for_name_again(self):
        self.action("disconnect")
        self.action("assistantStart")
        result=self.say("")
        self.assertEqual(result["state"]["phase"],"name")
        self.assertIn("vollständigen Namen",result["reply"])

    def test_menu_phrases_leave_every_activity(self):
        for phrase in ("Zurück zur Auswahl","Zurück zum Menü.","Andere Aktivität","Das reicht jetzt","Etwas anderes"):
            for activity in ("Plaudern","Basteln","Vorlesen"):
                self.say(activity)
                self.assertEqual(self.say(phrase)["state"]["phase"],"menu",(phrase,activity))

    def test_rate_commands_are_stored_per_profile(self):
        self.assertEqual(self.say("Sprich bitte langsamer.")["reply"],"Ich spreche jetzt langsamer.")
        self.assertEqual(self.say("Kannst du bitte etwas langsamer sprechen?")["reply"],"Langsamer geht es leider nicht.")
        self.say("Basteln")
        self.assertEqual(self.say("Sprich bitte schneller")["reply"],"Ich spreche jetzt schneller.")
        self.assertEqual(self.say("Sprich bitte schneller")["state"]["activity"]["index"],0)
        self.assertEqual(self.store.get_profile(self.pid)["rate"],1.25)
        self.assertEqual(self.store.get_profile(self.other)["rate"],1)
        self.action("connect",id=self.other)
        self.assertEqual(self.action("stop")["settings"]["rate"],1)

    def test_help_lists_commands_for_activity(self):
        self.say("Basteln")
        reply=self.say("Was kann ich sagen?")["reply"]
        self.assertTrue(reply.startswith("Sie können zum Beispiel sagen: Beim Basteln: Weiter"))
        self.assertIn("Sprich langsamer",reply)
        self.say("Vorlesen")
        self.assertIn("Vorlesen beenden",self.say("Hilfe")["reply"])

    def test_eight_steps_and_exit(self):
        result=self.say("Basteln")
        self.assertNotIn("repeatQuestion",result)
        self.assertEqual(self.say("Ja")["effect"],"wait")
        self.assertEqual(self.say("Ich falte noch")["effect"],"wait")
        self.assertEqual(self.say("Nein")["state"]["activity"]["index"],0)
        for index in range(8):
            item=result["state"]["activity"]
            self.assertEqual((item["index"],item["total"]),(index,8))
            self.assertTrue((Path(__file__).parent.parent/item["image"].lstrip("/")).is_file())
            self.assertEqual(self.say("Wiederholen")["state"]["activity"],item)
            result=self.say("Weiter")
        self.assertIn("Herzlichen Glückwunsch",result["reply"])
        self.assertEqual(result["state"]["phase"],"menu")
        self.say("Basteln")
        self.assertEqual(self.say("Ich möchte nicht mehr basteln")["state"]["phase"],"menu")
        self.assertIn("Welches Buch",self.say("Vorlesen")["reply"])
        self.assertIn("Als ich sechs",self.say("Prinz")["reply"])
        self.assertEqual(self.say("Nein")["state"]["phase"],"menu")
        self.assertIsNone(self.say("keine Lust zu reden")["state"]["profile"])

    def test_names_and_stale_edits(self):
        self.action("assistantStart")
        for _ in range(2):
            self.assertNotIn("Verwaltung",self.say("Testperson")["reply"])
        self.assertIn("Verwaltung",self.say("Testperson")["reply"])
        self.assertEqual(self.say("Hallo ich bin Testperson A")["state"]["phase"],"offer")
        old=self.store.get_profile(self.pid)
        self.store.add_interest(self.pid,"Garten")
        with self.assertRaises(ValueError):
            self.action("profile",id=self.pid,expected=old,**{k:old[k] for k in ("display_name","interests","address","rate")})
        self.assertEqual(self.store.get_profile(self.pid)["interests"],["Garten"])

    def test_changed_numbering(self):
        for body in ("A","B"):
            self.action("saveReminder",body=body)
        self.say("Meine Erinnerungen")
        self.action("deleteReminder",id=self.store.reminders(self.pid)[0]["id"],expected="A")
        result=self.say("Erinnerung Nummer eins löschen")
        self.assertIn("Erinnerung Nummer eins: B",result["reply"])
        self.assertEqual(self.store.get_profile(self.pid)["reminders"],["B"])

    def test_delayed_response_discarded(self):
        for op,params in [("stop",{}),("connect",{"id":self.other}),("disconnect",{})]:
            self.action("connect",id=self.pid)
            self.say("Plaudern")
            self.flow.session.clear()
            started,release = threading.Event(),threading.Event()
            def delayed(*_):
                started.set()
                release.wait(3)
                return "Private Testantwort","test"
            with patch("workflow.request_answer",delayed), ThreadPoolExecutor(1) as pool:
                future=pool.submit(self.flow.external,"answer",dict(ticket=self.flow.ticket,text="Test"))
                self.assertTrue(started.wait(2))
                self.action(op,**params)
                release.set()
                with self.assertRaises(Expired):
                    future.result(2)
                if self.flow.session:
                    self.assertEqual(self.flow.session.history,[])

    def test_text_succeeds_after_service_failure(self):
        self.say("Plaudern")
        self.flow.session.clear()
        d=dict(ticket=self.flow.ticket,text="Hallo")
        with patch("workflow.request_answer",side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                self.flow.external("answer",d)
        self.assertFalse(self.flow.session.history)
        with patch("workflow.request_answer",return_value=("Hallo Testperson","test")):
            self.assertEqual(self.flow.external("answer",d)["text"],"Hallo Testperson")
        self.assertEqual(len(self.flow.session.history),2)

