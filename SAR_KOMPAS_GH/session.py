"""Aktive Person und flüchtiger Gesprächsverlauf."""
from llm_client import MAX_HISTORY_MESSAGES, build_messages


class ChatSession:
    def __init__(self, store, profile_id):
        self.store = store
        self.profile_id = profile_id
        self.history = []
        self.store.get_profile(profile_id)

    def clear(self):
        self.history.clear()

    def profile(self):
        return self.store.get_profile(self.profile_id)

    def messages_for(self, text):
        # Vor jeder Anfrage frisch laden, kein veralteter Profil-Cache.
        return build_messages(self.profile(), self.history, text)

    def remember_exchange(self, text, answer):
        self.history.extend([
            {"role": "user", "content": text},
            {"role": "assistant", "content": answer},
        ])
        self.history = self.history[-MAX_HISTORY_MESSAGES:]

    def add_interest(self, value):
        changed = self.store.add_interest(self.profile_id, value)
        if changed:
            self.clear()
        return changed

    def remove_interest(self, value):
        changed = self.store.remove_interest(self.profile_id, value)
        if changed:
            self.clear()
        return changed
