"""Orbit Notes: a tiny fictional app used only for the AegisCI demo."""


def save_note(notes: dict[str, str], title: str, text: str) -> None:
    notes[title] = text
