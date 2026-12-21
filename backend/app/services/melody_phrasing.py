"""Develop a separate instrumental line against the original, unquantized clock."""
from statistics import median

from app.schemas.blueprint import HummedNote, PerformedNote


def _approach(left: int, right: int, palette: set[int]) -> int | None:
    # Use a passing degree already sung elsewhere. Do not guess major or minor
    # on an ambiguous third or fill leaps that define the character of the tune.
    direction = 1 if right > left else -1
    if 3 <= abs(right-left) <= 5:
        for distance in (2, 1):
            via = right-direction*distance
            if abs(via-left) <= 3 and via % 12 in palette:
                return via
    return None


def connect_phrase(notes: list[HummedNote], *, repeats: set[int] | None = None) -> list[PerformedNote]:
    """Keep the singer's landmarks. Only interpolate within the same breath."""
    if not notes:
        return []
    palette = {n.midi % 12 for n in notes}
    gaps = [round(b.start_sec-a.end_sec, 4) for a,b in zip(notes, notes[1:])]
    # In a deliberately detached performance even consonants can occupy a beat
    # subdivision. Infer the usual separation, with a firm limit for a breath.
    typical = median(gaps) if len(gaps) >= 4 else 0.
    breath = min(.54, max(.30, typical + .115))
    beat = median([b.start_sec-a.start_sec for a,b in zip(notes, notes[1:])] or [.6])
    result: list[PerformedNote] = []
    previous_fill = -2.
    for i,n in enumerate(notes):
        prev = result[-1] if result else None
        if not prev or gaps[i-1] >= breath:
            articulation = "attack"
        else:
            same = prev.midi == n.midi
            if same and gaps[i-1] <= .115 and not (repeats and i in repeats):
                # A brief unvoiced frame inside a single vowel is not a new pick.
                prev.end_sec = n.end_sec
                continue
            articulation = "repeat" if same else "legato"
            distance = n.start_sec-prev.start_sec
            passing = _approach(prev.midi,n.midi,palette)
            if (passing is not None and distance >= .55 and n.end_sec-n.start_sec >= .18
                    and n.start_sec-previous_fill >= max(1.3,2*beat)):
                # A light pickup before the destination. Leave at least 70% of
                # the time between onsets to the original melody note.
                length = min(.30*distance, max(.145, min(.24,beat/3)))
                prev.end_sec = round(n.start_sec-length,4)
                result.append(PerformedNote(midi=passing, start_sec=prev.end_sec,
                                            end_sec=n.start_sec, articulation="passing"))
                previous_fill = n.start_sec
            else:
                prev.end_sec = n.start_sec
        result.append(PerformedNote(midi=n.midi, start_sec=n.start_sec,
                                    end_sec=n.end_sec, articulation=articulation))
    return result
