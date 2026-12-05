from backend.modules.nlp.segment import sat_fallback


class NewlineSplittingSat:
    """Behaves like wtpsplit's default: always splits at newlines, and also after full stops."""

    def split(self, text, threshold=0.5):
        out = []
        for line in text.split("\n"):
            out += [p for p in line.replace(". ", ". \x00").split("\x00") if p]
        return out


def test_wrapped_lines_are_not_split(monkeypatch):
    monkeypatch.setattr(sat_fallback, "_get_sat", lambda name: NewlineSplittingSat())
    text = "The tenant has paid all taxes required on or prior to the\ndate hereof. The landlord\nagrees."
    parts = [text[a:b] for a, b in sat_fallback.split(text, "sat-3l-sm")]
    assert parts == ["The tenant has paid all taxes required on or prior to the\ndate hereof.",
                     "The landlord\nagrees."]
