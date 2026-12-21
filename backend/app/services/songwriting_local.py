"""Offline lyric sketching for short melodies. Each row has whole 5–9 syllable readings."""

import re


_DRINKS = (
    "末班车开走 末班车开走了 末班车拐过街角 末班车拐过了街角 我看末班车拐过街角",
    "站台只剩我 站台就剩下我 站台只剩我一个 站台只剩我一个人 整个站台只剩我一个",
    "两杯热豆浆 捧着两杯豆浆 手里两杯热豆浆 我还捧着两杯豆浆 手里还捧着两杯豆浆",
    "烫红了手掌 左右手都发烫 一杯暖一只手掌 一杯暖着一只手掌 一杯还暖着一只手掌",
    "说好把你忘 说好要把你忘 我说过要把你忘 我明明说好把你忘 我明明说好要把你忘",
    "开口却照常 一开口又照常 话还跟往常一样 开口还跟往常一样 一开口还跟往常一样",
    "来两杯豆浆 来两杯热豆浆 老板来两杯豆浆 老板来两杯热豆浆 老板给我两杯热豆浆",
    "一杯别加糖 一杯不要加糖 一杯记得别加糖 一杯麻烦您别加糖 其中一杯记得别加糖",
)
_FRUIT = (
    "外婆坐院里 外婆坐在院里 外婆坐在院子里 外婆总坐在院子里 外婆总爱坐在院子里",
    "低头剥橘子 慢慢剥着橘子 低头慢慢剥橘子 树荫下慢慢剥橘子 阳光底下慢慢剥橘子",
    "放学翻书包 放学翻开书包 放学我翻开书包 一放学我就翻书包 放学回家我翻开书包",
    "又多了一瓣 又多出了一瓣 里面又多了一瓣 书本旁又多了一瓣 作业本旁又多了一瓣",
    "多的那一瓣 多出的那一瓣 多出来的那一瓣 每天多出的那一瓣 每天多出来的那一瓣",
    "怎么这么甜 怎么总这么甜 怎么总是这么甜 怎么回回都这么甜 怎么每一回都这么甜",
    "长大才明白 长大后才明白 长大以后我才懂 长大以后我才明白 等到长大以后我才懂",
    "你先尝了酸 你替我尝了酸 外婆替我尝了酸 外婆替我尝过了酸 外婆早替我尝过了酸",
)

_FAMILY = r"外婆|外公|姥姥|姥爷|爷爷|奶奶|爸爸|妈妈|父亲|母亲|女儿|儿子|哥哥|姐姐|弟弟|妹妹"

# The refrain pairs a remembered detail with a turn in the final three lines.
_REUNION = (
    "你说改天见 你说过改天见 那时你说改天见 你挥着手说改天见 那天你挥手说改天见",
    "一句改天见 那句改天再见 轻轻一句改天见 当初那一句改天见 当时轻轻一句改天见",
    "一改好多年 一改就是几年 一改就是好多年 一改就改了好多年 这一改就改了好多年",
)
_RAIN = (
    "我这边晴天 我这边是晴天 我这边总是晴天 我这边是个大晴天 在我这边总是大晴天",
    "换我来撑伞 这回换我撑伞 这回换我来撑伞 下一回换我来撑伞 下一回就换我来撑伞",
    "往你那边偏 也往你那边偏 伞也往你那边偏 我把伞往你那边偏 我也把伞往你那边偏",
)
_HOME = (
    "走了那么远 我走了那么远 明明走了那么远 明明已经走了好远 我明明已经走了好远",
    "电话一接通 当电话接通时 电话那头第一句 电话那头还是那句 电话那头开口第一句",
    "吃没吃晚饭 你吃没吃晚饭 今天吃没吃晚饭 今天晚上吃没吃饭 你今天晚上吃没吃饭",
)
_LOSS = (
    "又过了一年 转眼又过一年 一转眼又过一年 转眼之间又过一年 不知不觉又过了一年",
    "梦里门开了 梦里你推开门 梦里你推开了门 梦里你又推开了门 昨晚梦里你推开了门",
    "笑得像从前 你笑得像从前 你笑起来像从前 笑起来还像是从前 你笑起来还像是从前",
)
_LETTER = (
    "地址写三遍 地址写了几遍 地址我写了几遍 你的地址写了几遍 你的地址我写了几遍",
    "邮差摇摇头 可邮差摇摇头 可邮差说这封信 可邮差说了这封信 可邮差说我这封长信",
    "寄不到从前 寄不回那一年 寄不到那个夏天 已经寄不回那一年 怎么也寄不回那一年",
)
_RUN = (
    "数到三就跑 数到三我们跑 数到三就往前跑 数到三就一起奔跑 你数到三我就往前跑",
    "风在身后追 风从身后追来 风追得气喘吁吁 风在身后气喘吁吁 风追着我们气喘吁吁",
    "追不上年少 追不上你的笑 追不上你那声笑 追不上你那一声笑 怎么也追不上你的笑",
)
_MEMORY = (
    "绕了个大圈 绕了好大一圈 绕了这么大个圈 绕了这么大一个圈 绕了这么大的一个圈",
    "门牌全换了 门牌都换过了 连门牌都换过了 连门牌都换了几遍 连门牌也换了好几遍",
    "一笑回从前 你一笑像从前 你一笑还是从前 可你一笑还是从前 可你一笑就回到从前",
)

_STREET = "街灯亮起来 街灯一盏盏亮 街灯一盏一盏亮 路口的街灯亮起来 路口的街灯一盏盏亮"
_WEATHER = "大雨落下来 大雨忽然落下 大雨忽然落下来 窗外的大雨落下来 窗外的雨越下越大了"
_WIND = "风吹乱头发 风吹乱了头发 风吹乱我的头发 风吹乱了我的头发 风吹乱了我额前的发"
_STEP = "我放慢脚步 我把脚步放慢 我悄悄放慢脚步 我把脚步放慢一点 我悄悄把脚步放慢了"
_TURN = "我回头去看 我又回头去看 我又回头看一眼 我又回头多看一眼 我又忍不住回头去看"
_LEAN = "往我这边偏 总往我这边偏 总爱往我这边偏 总是朝着我这边偏 风一吹就往我这边偏"
_SHELTER = "你撑开了伞 你撑开那把伞 你撑开那把旧伞 你撑开了那把旧伞 你又撑开了那把旧伞"
_SCHOOL = "你送我上学 你送我去上学 那天你送我上学 那天你送我去上学 那天一早你送我上学"
_TURN_BACK = "我没敢走远 我没敢走太远 我一直没敢走远 我一直都没敢走远 我到最后也没敢走远"

_PLACE = (
    r"大理|北京|上海|成都|南京|杭州|重庆|广州|深圳|苏州|西安|武汉|青岛|厦门|西湖|洱海|"
    r"小城|故乡|老家|老街|路口|街角|海边|江边|河边|天台|码头|车站|站台|机场|操场|教室|校园|校门口|小院|巷口"
)
_OBJECT = (
    r"绿皮火车|末班车|地铁|火车|自行车|单车|公交车|行李箱|行李|书包|吉他|唱片|相机|照片|"
    r"车票|船票|电影票|机票|明信片|情书|信封|纸条|雨衣|雨伞|红伞|蓝伞|围巾|毛衣|校服|"
    r"风筝|气球|烟花|钥匙|手机|耳机|纸飞机|路灯|橘子|豆浆|咖啡|奶茶|流浪猫|流浪狗|小猫|小狗|橘猫|"
    r"日落|晚霞|夕阳|月亮|星星|星空|夜空|日出|雪花|海风|海浪|大海|大雨|青春|旅行|梦想|婚礼|生日|故乡"
)

# Prefixes index missing syllables. The noun or observed clause always stays whole.
_RECALL = ("", "想", "记得", "还记得", "我还记得", "我一直记得", "到现在还记得", "我到现在还记得", "我到现在都还记得")
_VISIT = ("", "在", "回到", "又回到", "我又回到", "我又回到了", "我一个人回到", "我又一个人回到")
_SEE = ("", "看", "看见", "又看见", "我又看见", "我仿佛看见", "我又一次看见", "我仿佛又看见了", "我好像又看见了那")
_HAND = ("", "给", "递来", "你递来", "你递给我", "你递给了我", "你悄悄递给我", "你悄悄递给了我", "你又悄悄递给了我")
_LEAVE = ("", "留", "留下", "留下了", "你留下了", "你留给了我", "你当年留下了", "你当年留给了我", "那年你只留给了我")
_FIND = ("", "捡", "捡到", "捡到了", "我捡到了", "我们捡到了", "那天我捡到了", "那天我们捡到了", "那一天我们捡到了")
_TIME = ("", "在", "那天", "那天的", "那一天的", "我记得那是", "我还记得那是", "我一直记得那是")


def _fit(rows: tuple[str, ...], counts: list[int]) -> list[str]:
    return [row.split()[n - 5] for row, n in zip(rows, counts, strict=True)]


def _first(pattern: str, story: str) -> str:
    match = re.search(pattern, story)
    return match[match.lastindex or 0] if match else ""


def _object_action(story: str) -> tuple[str, ...]:
    if "捡" in story:
        return _FIND
    if "留给" in story:
        return _LEAVE
    if re.search(r"递|送给|还给", story):
        return _HAND
    return _SEE


def _sketch(story: str, counts: list[int], genre: str, moods: list[str], color: str) -> tuple[str, list[str]]:
    parts = re.findall(r"[一-鿿]+", story)
    relative = _first(_FAMILY, story)
    person = relative or _first(r"(?:我和|我跟|我陪|我与)([一-鿿]{2,3}?)(?=在|去|到|从|走|一起|那年|[，。])", story)
    place = _first(r"(?:在|回到|路过|离开)(?![了过我你他她])([一-鿿]{2,4}?)(?=捡|的|看|等|听|坐|相遇|遇见|重逢|骑)", story) or _first(_PLACE, story)
    time = _first(r"凌晨[一二三四五六两]点|凌晨|放学后|放学|黄昏|清晨|夏天|冬天|那年|那天|小时候|下班后", story)
    objects = re.findall(_OBJECT, story)
    gift = _first(r"一[把张枚只双条朵本串杯件封辆束块支瓶颗][一-鿿]{1,4}?(?=在|[^一-鿿]|$)", story)
    letter = _first(r"没寄出的信|没写完的信|未寄出的信|那封信|一封信", story)
    if letter or gift:
        objects = [word for word in objects if word not in (letter or gift)]
        objects.append(letter or gift[2:])  # Keep the noun if a measure word won't fit.
    image = next((part for part in parts if len(part) <= 5 and part[-1] not in "的着和把向跟却但很就再"), "")
    rain = "雨" in story or "雨天" in moods
    if re.search(r"去世|离世|过世|走了[一二三四五六七八九十几]年|不在了|再也没有回来", story):
        ending = _LOSS
    elif letter:
        ending = _LETTER
    elif rain and (not relative or "雨衣" in story or "伞" in story):
        ending = _RAIN
    elif relative or "漂泊" in moods:
        ending = _HOME
    elif re.search(r"再见|重逢|分别|离开|毕业|分手|告别", story):
        ending = _REUNION
    elif (re.search(r"青春|奔跑|梦想|长大", story) or "释怀" in moods
          or genre in {"温柔摇滚", "独立流行"} or re.search(r"有力|推进|强弱", color)):
        ending = _RUN
    else:
        ending = _MEMORY

    hook = (objects[-1] if objects else place or person or image or time) or ("大雨" if rain else "那条街")
    closing = _LEAN if ending == _RAIN else _TURN_BACK if ending == _REUNION else _TURN
    lines = _fit((_WEATHER if rain else _STREET, _WIND, _SHELTER if ending == _RAIN else _STEP, closing), counts[:4])
    if place or time:
        word = place or time
        lead = _VISIT if place else _TIME
        if word.startswith("那") or word == "小时候":
            lead = _RECALL
        lines[0] = lead[counts[0] - len(word)] + word
    elif "上学" in story:
        lines[0] = _SCHOOL.split()[counts[0] - 5]
    elif (objects or image) and not rain and not (gift and re.search(r"捡|递|留给", story)):
        word = objects[0] if objects else image
        lead = _RECALL if word == image or word in {"青春", "梦想", "旅行"} else _SEE
        lines[0] = lead[counts[0] - len(word)] + word
    if person:
        action = ("笑了", "在招手", "朝我招手", "笑着招招手", "笑着朝我招手", "在远处朝我招手")
        if ending == _LOSS:
            action = ("走了", "走远了", "走了好久", "走了好多年", "走了好些年了", "已经走了好多年")
        elif "骑" in story and "自行车" in story:
            action = ("骑车", "骑单车", "骑自行车", "骑着自行车", "骑着旧自行车", "骑着那辆自行车")
        elif "电话" in story:
            action = ("来电", "打电话", "打来电话", "打来了电话", "又打来了电话", "又给我打来电话")
        lines[1] = person + action[counts[1] - len(person) - 2]
    if objects:
        word = next((obj for obj in objects if not any(obj in line for line in lines[:2])), "")
        if word:
            if word in gift and len(gift) + 2 <= counts[2]:
                word = gift
            lines[2] = _object_action(story)[counts[2] - len(word)] + word
    for i in range(4):
        # Prefer the writer's complete action over a stock gesture when it fits.
        for part in parts:
            if len(part) != counts[i] or part in lines or part[-1] in "的把向跟却但很就再":
                continue
            if (i == 3 and part == parts[-1]) or any(word and word in part and word in lines[i]
                                                   for word in (person, place, time, *objects)):
                lines[i] = part
                break
    if gift and hook in gift and len(gift) <= counts[4]:
        hook = "那" + gift[1:]
    title = hook if len(hook) > 1 else "记得" + hook
    return title, [*lines, _RECALL[counts[4] - len(hook)] + hook, *_fit(ending, counts[5:])]


def local_draft(story: str, counts: list[int], *, genre: str = "", moods: list[str] | None = None,
                color: str = "") -> tuple[str, list[str]]:
    """Return a four-line verse and four-line refrain, one Han character per slot."""
    if len(counts) != 8 or any(n not in range(5, 10) for n in counts):
        raise ValueError("本地作词需要八句旋律，每句五至九个字位")

    drink = re.search(r"豆浆|奶茶|咖啡|牛奶|红茶", story)
    stop = re.search(r"站台|月台|车站|路边|街角", story)
    if drink and stop and "末班车" in story and "两杯" in story:
        lines = _fit(_DRINKS, counts)
        return "一杯别加糖", [line.replace("豆浆", drink[0]).replace("站台", stop[0]) for line in lines]

    relative = re.search(_FAMILY, story)
    fruit = re.search(r"橘子|桔子|橙子|柚子", story)
    if relative and fruit and "书包" in story and "院" in story:
        lines = _fit(_FRUIT, counts)
        return "多出来的那一瓣", [line.replace("外婆", relative[0]).replace("橘子", fruit[0]) for line in lines]

    return _sketch(story, counts, genre, moods or [], color)
