"""Generate an immutable, fully offline playback snapshot. User text never enters JS."""
import base64
from html import escape
from PIL import Image

from .lyric_editor import project_timeline


def write_share_card(output, master, cover, project, window):
    def embed(path):
        return base64.b64encode(path.read_bytes()).decode('ascii')
    try:
        with Image.open(cover) as artwork:
            if (artwork.format, artwork.mode, artwork.size) != ('JPEG', 'RGB', (3000,3000)):
                raise ValueError('副歌卡片封面规格无效')
            artwork.load()
    except OSError as exc:
        raise ValueError('副歌卡片封面无法读取') from exc
    title = escape(project.get('selected_title') or project['blueprint']['song_title_candidates'][0])
    texts = {l['line_id']:l['text'] for s in project['blueprint']['lyrics_structured'] for l in s['lines']}
    start, duration = window['start_sec'], window['duration_sec']
    rows = []
    for line in project_timeline(project):
        a, b = max(0.,line.start_time_sec-start), min(duration,line.end_time_sec-start)
        if a < b:
            rows.append(f'<li data-start="{a:.3f}" data-end="{b:.3f}">{escape(texts[line.line_id])}</li>')
    timing = '项目手动时间' if project.get('lyric_timings') else '项目估算时间'
    output.write_text(f"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; media-src data:; style-src 'unsafe-inline'; script-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>{title} · 声律工坊</title><style>
*{{box-sizing:border-box}}body{{margin:0;background:#121110;color:#f5f0e6;font:1rem/1.6 system-ui}}main{{max-width:34rem;margin:auto;padding:1.4rem;background:#1c1a17;border-radius:1rem;text-align:center}}
.disc{{width:min(68vw,16rem);aspect-ratio:1;margin:auto;border-radius:50%;display:grid;place-items:center;background:repeating-radial-gradient(#272525 0 2px,#121110 3px 5px);animation:spin 8s linear infinite;animation-play-state:paused}}
.playing .disc{{animation-play-state:running}}.disc img{{width:48%;border-radius:50%}}audio{{max-width:100%}}ol{{list-style:none;padding:0}}li{{color:#c6bcae}}li.active{{color:#ffba58;font-weight:bold}}small{{color:#e2b877}}@keyframes spin{{to{{transform:rotate(360deg)}}}}@media(prefers-reduced-motion:reduce){{.disc{{animation:none}}}}
</style></head><body><main><small>声律工坊 · 30 秒副歌录唱快照</small><h1>{title}</h1>
<div class="disc"><img alt="录制时的专辑封面" src="data:image/jpeg;base64,{embed(cover)}"></div>
<p>歌词时间 · {timing}，尚未按本次副歌录唱校对。</p><audio controls preload="metadata" aria-label="播放录唱副歌" src="data:audio/wav;base64,{embed(master)}"></audio><ol>{''.join(rows)}</ol>
</main><script>
const audio=document.querySelector('audio'), rows=document.querySelectorAll('li');
function update(){{for(const row of rows)row.classList.toggle('active',audio.currentTime>=Number(row.dataset.start)&&audio.currentTime<Number(row.dataset.end));}}
audio.addEventListener('playing',()=>document.body.classList.add('playing'));
for(const event of ['pause','ended','waiting','seeking','stalled','error'])audio.addEventListener(event,()=>document.body.classList.remove('playing'));
for(const event of ['timeupdate','seeked','loadedmetadata'])audio.addEventListener(event,update);
</script></body></html>""",encoding='utf-8')
