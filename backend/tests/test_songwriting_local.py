import re

import pytest

from app.services.lyric_editor import tone_profile


STATION = "末班车开走了，我一个人坐在站台，手里的两杯豆浆还热着。"
COURTYARD = "小时候外婆总坐在院子里剥橘子，放学回家，书包里就多了一瓣。"
REUNION = "我和小满在大理的码头重逢。她递给我一张旧船票。"
METERS = [[n] * 8 for n in range(5, 10)] + [[9, 6, 5, 8, 7, 9, 7, 6], [6, 7, 6, 5, 7, 7, 7, 6]]


@pytest.mark.parametrize("counts", METERS)
@pytest.mark.parametrize("story", [
    STATION, COURTYARD, REUNION, "海", "", "🎶 123", "雨天", "一封没寄出的信", "爸爸回来了", "青春",
    "爷爷去世了，留给我一块手表。", "我和李小雪在西安街头打电话", "爸爸骑着自行车送我上学，雨衣总往我这边斜。",
])
def test_draft_fits_each_note_group_with_complete_singable_lines(story, counts):
    from app.services.songwriting_local import local_draft

    title, lines = local_draft(story, counts)
    assert re.fullmatch(r"[\u3400-\u9fff]+", title)
    assert [len(line) for line in lines] == counts
    assert len(set(lines)) >= 7
    for line in lines:
        assert tone_profile(line).supported
        assert line[-1] not in "的把向跟却但很就再"
        assert "那那" not in line
    # Mandarin rhymes can share a final despite different medial glides.
    finals = [tone_profile(line).rhyme_final for line in (lines[5], lines[7])]
    assert finals[0].lstrip("iuvü") == finals[1].lstrip("iuvü")


@pytest.mark.parametrize("counts", METERS)
@pytest.mark.parametrize("story,scene,hook", [
    (STATION, ["末班车", "站台", "两杯", "豆浆"], "豆浆"),
    (COURTYARD, ["外婆", "院", "橘子", "书包", "一瓣"], "一瓣"),
])
def test_verse_sets_the_scene_and_chorus_returns_to_a_detail(story, scene, hook, counts):
    from app.services.songwriting_local import local_draft

    _, lines = local_draft(story, counts)
    assert all(any(word in line for line in lines[:4]) for word in scene)
    assert any(hook in line for line in lines[4:])


def test_revised_story_does_not_reintroduce_old_people_or_props():
    from app.services.songwriting_local import local_draft

    for original, before, after in [(STATION, "豆浆", "奶茶"), (COURTYARD, "外婆", "爷爷")]:
        title, lines = local_draft(original.replace(before, after), [7] * 8)
        assert any(after in line for line in lines)
        assert before not in title + "".join(lines)


def test_unlisted_place_and_keepsake_can_make_it_into_the_lyrics():
    from app.services.songwriting_local import local_draft

    story = "我和阿明在鹤桥捡到一枚蓝色纽扣。"
    title, lines = local_draft(story, [6, 7, 6, 5, 7, 7, 7, 6])
    assert "纽扣" in title
    assert all(any(word in line for line in lines) for word in ["鹤桥", "捡", "阿明", "蓝色纽扣"])


@pytest.mark.parametrize("story,retained,spurious", [
    ("六年前她离开了我的家乡，昨天在机场又遇到了她。", "机场", "走到了我"),
    ("那年盛夏，爱过你", "盛夏", "那一天的那年"),
    ("爷爷去世了，留给我一块手表。", "手表", "电话"),
    ("她递给我一张纸。", "一张纸", "递给了我纸"),
    ("有一只猫在路口等我。", "猫", "看见猫在"),
])
def test_retains_the_whole_image_in_context(story, retained, spurious):
    from app.services.songwriting_local import local_draft

    _, lines = local_draft(story, [6, 7, 6, 5, 7, 7, 7, 6])
    assert any(retained in line for line in lines)
    assert not any(spurious in line for line in lines)


@pytest.mark.parametrize("story,details", [
    (REUNION, ["小满", "大理", "船票"]),
    ("爸爸骑着自行车送我上学，雨衣总往我这边斜。", ["爸爸", "自行车", "雨衣"]),
    ("绿皮火车，母亲装满的行李。离开小城那天，雨一直没停。", ["火车", "母亲", "行李"]),
    ("凌晨两点，末班车驶过空荡的街。口袋里还有一封没寄出的信。", ["末班车", "信"]),
])
def test_other_stories_keep_distinctive_details_including_in_the_chorus(story, details):
    from app.services.songwriting_local import local_draft

    _, lines = local_draft(story, [7, 6, 7, 8, 7, 6, 7, 8])
    assert all(any(word in line for line in lines) for word in details)
    assert any(word in line for word in details for line in lines[4:])
    assert not any("豆浆" in line or "橘子" in line for line in lines)


def test_without_a_story_musical_direction_guides_the_draft_reproducibly():
    from app.services.songwriting_local import local_draft

    meter = [6, 7, 6, 7, 7, 8, 7, 9]
    quiet = dict(genre="城市民谣", moods=["深夜", "雨天"], color="轻声叙述")
    rainy = local_draft("", meter, **quiet)
    assert rainy == local_draft("", meter, **quiet)
    assert any("雨" in line for line in rainy[1])
    assert rainy != local_draft("", meter, genre="温柔摇滚", moods=["释怀"], color="有力上行")


@pytest.mark.parametrize("counts", [[7] * 7, [8] * 9, [4] + [7] * 7, [7] * 7 + [10]])
def test_unsupported_meters_fail_instead_of_cutting_off_a_sentence(counts):
    from app.services.songwriting_local import local_draft

    with pytest.raises(ValueError):
        local_draft(STATION, counts)
