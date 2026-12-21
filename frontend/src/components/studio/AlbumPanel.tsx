"use client";
import { useState } from 'react';
import type { ProjectDetail, RedrawCoverRequest } from '@/types/studio';

export function AlbumPanel({project,busy,onSelect,onRedraw}:{project:ProjectDetail;busy:boolean;onSelect:(url:string)=>Promise<void>;onRedraw:(theme:RedrawCoverRequest['theme'])=>Promise<void>}) {
  const [theme,setTheme]=useState<RedrawCoverRequest['theme']>('amber-night'),[copyState,setCopyState]=useState('');
  const assets=project.full_assets!;const cover=project.selected_cover_url||assets.cover_candidates[0];
  async function copyStory(){try{await navigator.clipboard.writeText(project.blueprint.netease_story_pack.pinned_comment);setCopyState('乐评已复制');}catch{setCopyState('复制受限，请选中文字后手动复制');}}
  return <aside className="album-panel" aria-label="专辑视觉画布"><div className="desk-section-title"><h2>专辑封面</h2><span>3000 × 3000</span></div><img className="studio-cover" src={cover} alt="当前无文字专辑封面" width={3000} height={3000}/>
    <div className="studio-cover-choices" aria-label="封面候选">{assets.cover_candidates.map((url,i)=><button key={url} aria-label={`选择封面 ${i+1}`} aria-pressed={url===cover} disabled={busy} onClick={()=>void onSelect(url)}><img src={url} alt="" width={100} height={100}/>{url===cover&&<span aria-hidden="true">✓</span>}</button>)}</div>
    <label className="art-theme">换一种画面氛围<select value={theme} disabled={busy} onChange={e=>setTheme(e.target.value as RedrawCoverRequest['theme'])}><option value="amber-night">暖灯夜窗</option><option value="blue-rain">蓝调雨夜</option><option value="sepia-road">旧日暖棕</option></select></label><button className="redraw-button" disabled={busy} onClick={()=>void onRedraw(theme)}>按这个氛围重绘</button><a className="cover-download" href={cover} download>下载无文字高清封面 ↗</a>
    {!project.mock_mode && <p className="studio-disclosure">首图与两种配色共用一张 Gemini 原图，已放大到 3000 像素。重绘会生成新图，每次约 0.034 美元。请核对画面无文字。</p>}
    <section className="album-story"><div><h3>写给听见这首歌的人</h3><button className="text-button" onClick={()=>void copyStory()}>复制乐评</button></div><blockquote>{project.blueprint.netease_story_pack.pinned_comment}</blockquote>{copyState&&<p role="status" className="field-note">{copyState}</p>}<details><summary>制作手记</summary><p>{project.blueprint.netease_story_pack.liner_notes}</p></details></section>
  </aside>;
}
