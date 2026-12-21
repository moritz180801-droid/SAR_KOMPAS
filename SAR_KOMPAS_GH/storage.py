"""Additive Erweiterungen für die lokale Weboberfläche."""
from database import ProfileStore


class WebStore(ProfileStore):
    def __init__(self, path):
        super().__init__(path, check_same_thread=False)
        self.connection.executescript("""
            CREATE TABLE IF NOT EXISTS model_usage (
                alias TEXT NOT NULL, reported_model TEXT NOT NULL,
                responses INTEGER NOT NULL DEFAULT 1,
                first_seen TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                last_seen TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (alias, reported_model)
            );
            CREATE TABLE IF NOT EXISTS details (
                profile_id TEXT PRIMARY KEY REFERENCES profiles(id) ON DELETE CASCADE,
                address TEXT NOT NULL DEFAULT 'Sie', rate REAL NOT NULL DEFAULT 1
            );
            CREATE TABLE IF NOT EXISTS reminders (
                id INTEGER PRIMARY KEY AUTOINCREMENT, profile_id TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
                body TEXT NOT NULL
            );
        """)

    def record_model(self, alias, reported_model):
        with self.connection as db:
            db.execute("""
                INSERT INTO model_usage (alias, reported_model) VALUES (?, ?)
                ON CONFLICT(alias, reported_model) DO UPDATE SET
                    responses = responses + 1, last_seen = CURRENT_TIMESTAMP
            """, (alias, (reported_model or "").strip()))

    def reported_models(self):
        rows = self.connection.execute("SELECT * FROM model_usage ORDER BY alias, reported_model")
        return [dict(row) for row in rows]

    def get_profile(self, pid):
        profile = super().get_profile(pid)
        row = self.connection.execute("SELECT address,rate FROM details WHERE profile_id=?", (pid,)).fetchone()
        profile.update(dict(row) if row else dict(address="Sie",rate=1))
        profile["reminders"] = [row["body"] for row in self.reminders(pid)]
        return profile

    def save_profile(self, pid, data):
        name = data["display_name"].strip()
        if not name:
            raise ValueError("Bitte einen Anzeigenamen eingeben.")
        interests = {v.strip().casefold(): v.strip() for v in data["interests"] if v.strip()}
        with self.connection as db:
            if pid:
                if "expected" in data and data["expected"] != self.get_profile(pid):
                    raise ValueError("Das Profil wurde inzwischen geändert. Bitte erneut auswählen.")
                db.execute("UPDATE profiles SET display_name=? WHERE id=?", (name,pid))
            else:
                from uuid import uuid4
                pid = str(uuid4())
                db.execute("INSERT INTO profiles(id,display_name) VALUES(?,?)",(pid,name))
            address = data.get("address", self.get_profile(pid)["address"])
            if address not in {"Sie","Du"}:
                raise ValueError("Anrede muss Sie oder Du sein.")
            rate = data.get("rate", self.get_profile(pid)["rate"])
            if rate not in (0.75,1,1.25,1.5):
                raise ValueError("Bitte ein angebotenes Tempo wählen.")
            db.execute("INSERT OR REPLACE INTO details VALUES(?,?,?)",(pid,address,rate))
            db.execute("DELETE FROM interests WHERE profile_id=?", (pid,))
            db.executemany("INSERT INTO interests VALUES(?,?,?)",[(pid,v,k) for k,v in interests.items()])
        return pid

    def delete_profile(self,pid):
        with self.connection as db:
            db.execute("DELETE FROM profiles WHERE id=?", (pid,))

    def reminders(self,pid):
        return [dict(r) for r in self.connection.execute("SELECT id,body FROM reminders WHERE profile_id=? ORDER BY id",(pid,))]

    def change_reminder(self,pid,rid,body=None,expected=None):
        with self.connection as db:
            if body is not None:
                body=body.strip()
                if not body or len(body)>1000:
                    raise ValueError("Bitte einen Erinnerungstext mit höchstens 1000 Zeichen eingeben.")
            if rid is None and body:
                db.execute("INSERT INTO reminders(profile_id,body) VALUES(?,?)",(pid,body))
                return
            args=(pid,rid,expected)
            if body is None:
                cursor=db.execute("DELETE FROM reminders WHERE profile_id=? AND id=? AND body=?",args)
            else:
                cursor=db.execute("UPDATE reminders SET body=? WHERE profile_id=? AND id=? AND body=?",(body,*args))
            if cursor.rowcount!=1:
                raise ValueError("Die Erinnerung hat sich geändert. Bitte die Liste erneut öffnen.")

    def set_address(self,pid,address):
        if address not in {"Sie","Du"}:
            raise ValueError("Bitte Sie oder Du wählen.")
        with self.connection as db:
            db.execute("INSERT INTO details(profile_id,address) VALUES(?,?) ON CONFLICT(profile_id) DO UPDATE SET address=excluded.address",(pid,address))

    def set_rate(self,pid,rate):
        if rate not in (0.75,1,1.25,1.5):
            raise ValueError("Bitte ein angebotenes Tempo wählen.")
        with self.connection as db:
            db.execute("INSERT INTO details(profile_id,rate) VALUES(?,?) ON CONFLICT(profile_id) DO UPDATE SET rate=excluded.rate",(pid,rate))
