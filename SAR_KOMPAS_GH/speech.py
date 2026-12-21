"""Spracheingabe/-ausgabe über die externe API: Aufnahmen und Antworttexte werden zur Transkription
bzw. Synthese an den API-Anbieter gesendet. Lokal wird nichts davon auf Datenträger gespeichert."""
from io import BytesIO
import re
import textwrap

VOICE = "nova"
STT_MODEL = "openai/whisper-large-v3-turbo"
TTS_MODEL = "tts-1-hd"


def transcribe(client, audio):
    response = client.audio.transcriptions.create(
        model=STT_MODEL, file=("aufnahme.wav", audio, "audio/wav"), language="de",
    )
    # Ein leeres Ergebnis ist kein Fehler: Der Dialog fragt dann erneut nach (Workflow.not_understood).
    return response.text.strip()


def synthesize(client, text):
    response = client.audio.speech.create(
        model=TTS_MODEL, voice=VOICE, input=text, response_format="wav",
    )
    return response.content


_MONTHS = "Januar Februar März April Mai Juni Juli August September Oktober November Dezember".split()
_SMALL = "null eins zwei drei vier fünf sechs sieben acht neun zehn elf zwölf dreizehn vierzehn fünfzehn sechzehn siebzehn achtzehn neunzehn".split()
_TENS = ("", "", "zwanzig", "dreißig", "vierzig", "fünfzig", "sechzig", "siebzig", "achtzig", "neunzig")


def _number(n):
    if n < 20:
        return _SMALL[n]
    if n < 100:
        tens, unit = divmod(n, 10)
        prefix = ("ein" if unit == 1 else _SMALL[unit]) + "und" if unit else ""
        return prefix + _TENS[tens]
    scale, word = (1000, "tausend") if n >= 1000 else (100, "hundert")
    head, tail = divmod(n, scale)
    return ("ein" if head == 1 else _number(head)) + word + (_number(tail) if tail else "")


def _spoken_date(match):
    from datetime import date
    fields = match.groupdict()
    try:
        day = date(int(fields["year"] or fields["iso_year"]), int(fields["month"] or fields["iso_month"]),
                   int(fields["day"] or fields["iso_day"]))
    except ValueError:
        return match[0]
    stem = {1:"erst", 3:"dritt", 7:"siebt", 8:"acht"}.get(day.day)
    if not stem:
        stem = _number(day.day) + ("t" if day.day < 20 else "st")
    before = match.string[:match.start()].casefold().rstrip()
    ending = "en" if re.search(r"\b(am|vom|zum|dem|den|ab|seit|bis)$", before) else "e" if re.search(r"\bder$",before) else "er"
    year = day.year
    year_word = (_number(year//100)+"hundert"+(_number(year%100) if year%100 else "")
                 if 1100 <= year < 2000 else _number(year))
    result = f"{stem}{ending} {_MONTHS[day.month-1]} {year_word}"
    if fields["hour"]:
        hour, minute = int(fields["hour"]), int(fields["minute"])
        result += " um " + ("ein" if hour == 1 else _number(hour)) + " Uhr"
        if minute:
            result += " " + _number(minute)
    return result


_DATE_FOR_SPEECH = re.compile(
    r"(?<![\w.])(?:(?P<day>\d{1,2})\.(?P<month>\d{1,2})\.(?P<year>\d{4})|"
    r"(?P<iso_year>\d{4})-(?P<iso_month>\d{2})-(?P<iso_day>\d{2}))(?!\w|\.\d)"
    r"(?:(?:,\s*|\s+um\s+|\s+)(?P<hour>[01]?\d|2[0-3]):(?P<minute>[0-5]\d)(?::00)?(?![:\d])(?:\s+Uhr)?)?"
)


_SPOKEN_PUNCTUATION = str.maketrans({"…": ".", ";": ",", "’": "'", " ": " ",
                                     **dict.fromkeys('«»‹›„“”‟"')})


def spoken_text(text):
    """Lesetext für die Synthese aufbereiten, ohne den Anzeigetext zu ändern."""
    text = re.sub(r"\\([*_`#>])", r"\1", text)
    text = re.sub(r"!?(\[([^\]]+)\])\([^\n)]+\)", r"\2", text)
    text = re.sub(r"(?m)^\s*(?:#{1,6}\s+|>\s*|[-+*•]\s+|\d+[.)]\s+)", "", text)
    text = re.sub(r"(?m)^\s*([-*_])(?:\s*\1){2,}\s*$", "", text)
    text = re.sub(r"(\*{1,3}|_{1,3})(?=\S)(.+?)(?<=\S)\1", r"\2", text)
    text = re.sub(r"`([^`]+)`", r"\1", text)
    text = text.translate(_SPOKEN_PUNCTUATION)
    # Nur freistehende Gedankenstriche ersetzen. Wortbindungen und Bereiche bleiben erhalten.
    text = re.sub(r"[ \t]+[-–—][ \t]+", ", ", text)
    text = re.sub(r"([.!?]),", r"\1", text)
    text = re.sub(r"\bSchritt (\d{1,2}) von (\d{1,2})\b",
                  lambda m: f"Schritt {_number(int(m[1]))} von {_number(int(m[2]))}", text)
    return _DATE_FOR_SPEECH.sub(_spoken_date, text.strip())


def speech_chunks(text, limit=220):
    """Kurze Anfragen; Satzgrenzen bevorzugen, lange Sätze an Wörtern teilen."""
    sentences = re.split(r"(?<=[.!?])\s+|\n+", spoken_text(text))
    chunks = []
    for sentence in sentences:
        for part in textwrap.wrap(sentence, width=limit):
            if chunks and len(chunks[-1]) + 1 + len(part) <= limit:
                chunks[-1] += " " + part
            else:
                chunks.append(part)
    return chunks


def join_audio(parts):
    """WAV-Abschnitte verbinden, nahezu digitale Stille am Rand kürzen und das Ende
    kurz ausblenden, damit die Wiedergabe nicht mit einem Knacken abbricht."""
    import numpy as np
    import soundfile as sf

    blocks = []
    expected = None
    for part in parts:
        samples, rate = sf.read(BytesIO(part), dtype="float32", always_2d=True)
        signature = (rate, samples.shape[1])
        if expected is not None and signature != expected:
            raise RuntimeError("Audioabschnitte haben unterschiedliche Formate.")
        expected = signature
        active = np.flatnonzero(np.max(np.abs(samples), axis=1) > 0.00003)
        if active.size:
            margin = int(rate * 0.12)
            start = max(0, int(active[0]) - margin)
            end = min(len(samples), int(active[-1]) + 1 + margin)
            samples = samples[start:end]
        blocks.append(samples)
    if not blocks:
        raise ValueError("Keine Audioabschnitte vorhanden.")
    audio = np.concatenate(blocks)
    fade = min(len(audio), int(expected[0] * 0.02))
    if fade:
        audio[-fade:] *= np.linspace(1, 0, fade, dtype="float32")[:, None]
    buffer = BytesIO()
    sf.write(buffer, audio, expected[0], format="WAV", subtype="FLOAT")
    return buffer.getvalue()
