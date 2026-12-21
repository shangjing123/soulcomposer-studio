"""Mandarin phrase cues and approximate, order-preserving lyric checks.

The ASR's syllables are evidence of pronunciation, never a semantic transcript.
Nothing from the recognizer is written back to the person's lyrics.
"""
from dataclasses import dataclass
from functools import lru_cache
import re

from pypinyin import lazy_pinyin
from pypinyin.constants import PHRASES_DICT


def _pause(line: str) -> str:
    # Treat existing punctuation, spacing and short phrases as deliberate.
    if not re.fullmatch(r"[\u3400-\u9fff]{9,}", line):
        return line
    # One caesura per line, favouring a complete phrase or a contrast.
    choices = []
    for i in range(3, len(line)-2):
        left, right = line[:i], line[i:]
        if left[-1] in "不没未别莫无勿把让在向从和与你我他的地得一这那只每很又正还为给被替是个盏总最更太都才也再":
            continue
        if right[0] in "的地得着了过们呢啊吧吗" or left[-1] == right[0]:
            continue
        if left.endswith(("不会","没有","还有","总是","已经","还没","可以","不能")):
            continue
        if left[-1]+right[0] in {"里面","身边","留给","相见","心里","南方","告别","一次","一点","最后","那天",
                               "后来","回家","相逢","再见","城市","很多","时候","落在","开门","藏在","站在","写在"}:
            continue
        protected = any(left[-n:]+right[:m] in PHRASES_DICT for n,m in ((1,1),(2,1),(1,2),(2,2)))
        if protected and not left.endswith(("说好","以后","之后","时候","雨滴")):
            continue
        strength = 2 if i % 2 == 0 else 0
        if right.startswith(("是","却","可是","还是","但是","直到","只是","如果","如今","后来","从此","再也",
                             "落在","留给","很多","总是","藏在","站在","写在","最")):
            strength += 4
        if right[0] in "我你他她" and left[-1] not in "见想爱等看听":
            strength += 3
        if left.endswith(("里面","身边","想要","时间","以后","之前")):
            strength += 4
        if left.endswith(("过","后","了","时","说好","的时候")) or right[0] in "不没未别":
            strength += 2
        choices.append((strength-abs(i-len(line)/2),i))
    if not choices:
        return line
    _, i = max(choices)
    return line[:i]+"，"+line[i:]


def prepare_lines(lines: list[str]) -> str:
    """Insert optional breath marks only in the model input, retaining all original characters."""
    return "\n".join(_pause(line) for line in lines)


@dataclass(frozen=True)
class VocalGrade:
    score: float
    coverage: float
    line_scores: tuple[float, ...]
    ending_score: float
    missing_negations: tuple[str, ...]
    missing_keywords: tuple[str, ...]
    matched_lines: int
    acceptable: bool


_NEGATIVE = set("不没沒未无無别別勿莫非")
# Not every occurrence is a logical negative.
_LEXICAL = {"告别","离别","分别","特别","区别","差别","永别","别人","别处","别的","别样",
            "告別","離別","分別","特別","區別","差別","永別","別人","別處","別的","別樣",
            "沉没","淹没","沉沒","淹沒","未来","未來","非常","莫名"}
_LIGHT = set("我你他她它们們有在的地得是了过過着著把将將而和与與这這那也啊哦呀呢吧吗嗎啦")
_INITIALS = re.compile(r"^(zh|ch|sh|[bpmfdtnlgkhjqxzcsywr])?(.*)$")
_ONSETS = ({"zh","z"},{"ch","c"},{"sh","s"},{"n","l"},{"b","p"},{"d","t"},
            {"g","k"},{"j","q"},{"zh","ch"},{"z","c"},{"f","h"})
_RHYMES = ({"an","ang"},{"en","eng"},{"in","ing"},{"ian","iang"},{"uan","uang"},
           {"ie","ian","ei"},{"ian","iao"},{"an","ao"})


@lru_cache(maxsize=4096)
def _likeness(a: str, b: str) -> float:
    if a == b:
        return 1.
    if a.startswith(":") or b.startswith(":"):
        return 0.
    i, r = _INITIALS.fullmatch(a).groups()
    j, s = _INITIALS.fullmatch(b).groups()
    if r == s and any(i in group and j in group for group in _ONSETS):
        return .75
    if i == j and any(r in group and s in group for group in _RHYMES):
        return .6
    return 0.


def _tokens(text):
    # Keep multi-character context for polyphonic characters, separate English words.
    clean = re.sub(r"\[[^\]\n]*\]", "", text)
    result = []
    for word in re.findall(r"[\u3400-\u9fff]+|[A-Za-z]+",clean):
        if word.isascii():
            result.append((word,":"+word.casefold()))
        else:
            result.extend(zip(word, lazy_pinyin(word, errors=lambda chars: list(chars))))
    return result


def _align(expected, heard):
    """A monotonic alignment uses each heard syllable at most once, including repeated lines."""
    m = len(heard)
    previous = [-.22*j for j in range(m+1)]
    actions = []
    for i,token in enumerate(expected):
        row = [previous[0]-.56]
        trace = bytearray(m+1)
        for j, other in enumerate(heard,1):
            # A substitution costs less than an omission plus a spurious ASR token.
            sub = previous[j-1]+1.5*_likeness(token,other)-.47
            # Prefer contiguous words over borrowing the same rhyme from
            # another line when two alignment paths have the same cost.
            if token == other and i and j>1 and expected[i-1] == heard[j-2] and actions[i-1][j-1] == 1:
                sub += .08
            drop = previous[j]-.56
            extra = row[-1]-.22
            best = max(sub,drop,extra)
            trace[j] = 1 if sub == best else 2 if extra == best else 0
            row.append(best)
        actions.append(trace)
        previous = row
    matched = [0.]*len(expected)
    positions = [None]*len(expected)
    i,j = len(expected),m
    while i and j:
        action = actions[i-1][j]
        if action == 1:
            matched[i-1] = _likeness(expected[i-1],heard[j-1])
            positions[i-1] = j-1
        i -= action != 2
        j -= action != 0
    return matched,positions


def grade(lines: list[str], transcript: str) -> VocalGrade:
    """Score an ASR pass against a short lyric draft, with separate confidence for the cadence."""
    verses = [tokens for line in lines if (tokens := _tokens(line))]
    if not verses:
        return VocalGrade(0.,0.,(),0.,(),(),0,False)
    target = [sound for row in verses for _,sound in row]
    transcript = re.sub(r"(?:字幕|詞曲|词曲|作曲|作詞|作词|詞|词|曲)\s*[:：][ \t]*[^\s，。！？；]*", "", transcript)
    heard = [sound for _,sound in _tokens(transcript)]
    strengths,positions = _align(target, heard)
    negations, keywords, scores = [], [], []
    seen = set()
    copies = 0
    pos = 0
    for row in verses:
        weights = strengths[pos:pos+len(row)]
        scores.append(sum(weights)/len(row))
        # The same sung sentence is allowed for a written refrain. If the
        # requested verbs differ, penalize a copy of a previous rendition.
        sung = tuple(heard[j] for j in positions[pos:pos+len(row)] if j is not None)
        intended = tuple(target[pos:pos+len(row)])
        if len(sung) >= 4 and sung in seen and sung != intended:
            copies += 1
        if sung == intended:
            seen.add(sung)
        for i, ((char,_),weight) in enumerate(zip(row,weights)):
            if weight >= .5:
                continue
            before = row[i-1][0] if i else ""
            after = row[i+1][0] if i+1<len(row) else ""
            if char in _NEGATIVE and before+char not in _LEXICAL and char+after not in _LEXICAL:
                negations.append(char)
            elif char not in _LIGHT:
                keywords.append(char)
        pos += len(row)
    fraction = sum(strengths)/len(target)
    # A rhyme heard earlier cannot stand in for the last word of this line.
    ending = scores[-1]*(.25+.75*strengths[-1])
    if positions[-1] is not None and len(heard)-positions[-1]-1 > 3:
        ending *= .3
    matched_lines = sum(x >= .5 for x in scores)
    score = (.55*fraction + .25*sum(scores)/len(scores) + .20*ending
             - .22*len(negations) - min(.15,.025*len(keywords)) - .12*copies)
    acceptable = (not negations and copies < 2 and fraction >= .5 and ending >= .35
                  and min(scores) >= .30 and matched_lines >= max(1,len(scores)-1))
    return VocalGrade(max(0.,min(1.,score)),fraction,tuple(scores),ending,tuple(negations),
                      tuple(keywords),matched_lines,acceptable)
