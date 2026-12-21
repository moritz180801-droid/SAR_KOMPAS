"""Lokale Speicherung ausdrücklich eingegebener Profilangaben."""
import sqlite3
from pathlib import Path


class ProfileStore:
    def __init__(self, path: Path, *, check_same_thread=True):
        self.connection = sqlite3.connect(path, check_same_thread=check_same_thread)
        self.connection.row_factory = sqlite3.Row
        self.connection.execute("PRAGMA foreign_keys = ON")
        self.connection.executescript("""
            CREATE TABLE IF NOT EXISTS profiles (
                id TEXT PRIMARY KEY,
                display_name TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS interests (
                profile_id TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
                value TEXT NOT NULL,
                normalized TEXT NOT NULL,
                PRIMARY KEY (profile_id, normalized)
            );
        """)

    def close(self):
        self.connection.close()

    def list_profiles(self):
        return [dict(row) for row in self.connection.execute(
            "SELECT id, display_name FROM profiles ORDER BY display_name, id"
        )]

    def get_profile(self, profile_id: str) -> dict:
        row = self.connection.execute(
            "SELECT id, display_name FROM profiles WHERE id = ?", (profile_id,)
        ).fetchone()
        if row is None:
            raise ValueError("Das Profil existiert nicht.")
        profile = dict(row)
        profile["interests"] = [item[0] for item in self.connection.execute(
            "SELECT value FROM interests WHERE profile_id = ? ORDER BY normalized",
            (profile_id,),
        )]
        return profile

    def add_interest(self, profile_id: str, value: str) -> bool:
        self.get_profile(profile_id)
        value = value.strip()
        if not value:
            raise ValueError("Bitte ein Interesse eingeben.")
        with self.connection:
            cursor = self.connection.execute(
                "INSERT OR IGNORE INTO interests VALUES (?, ?, ?)",
                (profile_id, value, value.casefold()),
            )
        return cursor.rowcount == 1

    def remove_interest(self, profile_id: str, value: str) -> bool:
        self.get_profile(profile_id)
        with self.connection:
            cursor = self.connection.execute(
                "DELETE FROM interests WHERE profile_id = ? AND normalized = ?",
                (profile_id, value.strip().casefold()),
            )
        return cursor.rowcount == 1
