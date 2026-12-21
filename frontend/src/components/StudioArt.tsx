const icons = {
  open:"M5 19 19 5M6 5h13v13",
  play:"M7 4.8a.8.8 0 0 1 1.2-.7l12 7.2a.8.8 0 0 1 0 1.4l-12 7.2A.8.8 0 0 1 7 19Z",
  pause:"M6 5h4v14H6zM14 5h4v14h-4z",
  next:"m5 5 11 7-11 7zM19 5v14",
  back:"m14 6-6 6 6 6", arrow:"M4 12h16m-6-6 6 6-6 6", down:"m5 9 7 7 7-7", plus:"M5 12h14M12 5v14",
  close:"M5 5l14 14M5 19 19 5", check:"m4 12 5 5L20 6",
  mic:"M9 6a3 3 0 0 1 6 0v6a3 3 0 0 1-6 0Zm-4 5a7 7 0 1 0 14 0m-7 7v4M9 22h6",
  voice:"M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20ZM8 19v-2a4 4 0 0 1 8 0v2M15 9a3 3 0 1 1-6 0 3 3 0 1 1 6 0Z",
  music:"M8 17V5l12-2v12M8 9l12-2M8 17a3 2.5 0 1 1-6 0 3 2.5 0 0 1 6 0Zm12-2a3 2.5 0 1 1-6 0 3 2.5 0 0 1 6 0Z",
  pen:"m4 16 13-13 4 4L8 20l-5 1ZM14 6l4 4M13 21h8",
  wave:"M2 10v4m4-9v14m4-16v18m4-15v12m4-10v8m4-6v4",
  tune:"M5 3v9m0 4v5m7-18v4m0 4v10m7-18v11m0 4v3M2.5 12h5v4h-5ZM9.5 7h5v4h-5Zm7 7h5v4h-5Z",
  library:"M3 4v16m5-16v16m4-16v16m4-16 5 15",
  sparkle:"m10 4 2.4 6.6L19 13l-6.6 2.4L10 22l-2.4-6.6L1 13l6.6-2.4ZM19 2v6m-3-3h6",
  disc:"M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0Zm-7 0a3 3 0 1 1-6 0 3 3 0 0 1 6 0ZM6 11a6.2 6.2 0 0 1 5-5m7 7a6.2 6.2 0 0 1-5 5",
  stack:"m3 7 9-4 9 4-9 4ZM3 12l9 4 9-4M3 17l9 4 9-4",
  shuffle:"M3 6h2c7 0 7 12 14 12h2m-3-3 3 3-3 3M3 18h2q3 .1 5-3m4-6q2-3 5-3h2m-3-3 3 3-3 3",
  audioFile:"M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8ZM14 2v6h6M8 14v1m3-4v7m3-6v5m3-3v1",
  cloud:"M7 17H6a4 4 0 0 1-1-8 7 7 0 0 1 14-1 5 5 0 0 1-1 10h-1M12 21V11m-4 4 4-4 4 4",
  replay:"M4 10a8 8 0 1 1 1 7m-2-7h6M3 10V4M12 8v5l3 1",
  copy:"M9 8h12v13H9zM6 16H3V3h12v2",
  radio:"M7 18a8 8 0 0 1 0-12m10 0a8 8 0 0 1 0 12M4 21a12 12 0 0 1 0-18m16 0a12 12 0 0 1 0 18M14 12a2 2 0 1 1-4 0 2 2 0 1 1 4 0Z",
  head:"M3 13v-2a9 9 0 1 1 18 0v2M3 12h4v8H5a2 2 0 0 1-2-2zm18 0h-4v8h2a2 2 0 0 0 2-2z",
};
export type IconName=keyof typeof icons;
export function Icon({name,size=20}:{name:IconName;size?:number}) {
  return <svg aria-hidden="true" width={size} height={size} viewBox="0 0 24 24" fill={name==="play"||name==="pause"?"currentColor":"none"}
    stroke="currentColor" strokeWidth={1.75} strokeLinecap="round" strokeLinejoin="round"><path d={icons[name]}/></svg>;
}
export function Brand() {
  return <a href="/" className="studio-brand" aria-label="声律工坊首页">
    <span lang="en">SoulComposer<sup>°</sup></span><small>声律工坊</small>
  </a>;
}
export function Art({index,source="places"}:{index:number;source?:"places"|"sleeves"}) {
  const n=source==="places"?3:2;
  return <span className="frame-art" aria-hidden="true"><span style={{
    backgroundImage:"url(/studio/"+source+".jpg)",backgroundSize:n*100+"%",
    backgroundPosition:(index%n)*100/(n-1)+"% "+Math.floor(index/n)*100/(n-1)+"%"
  }}/></span>;
}
export const rooms={dry:0,tavern:1,street:2} as const;
export const genreArt:Record<string,number>={"流行抒情":3,"城市民谣":2,"原声吉他":1,"独立流行":5,"复古港风":6,"微醺爵士":7,"温柔摇滚":8,
  "中文说唱":0,"旋律说唱":4,"当代R&B":6,"灵魂乐":1,"放克":5,"电子舞曲":4,"国风流行":3,"独立摇滚":0,"流行朋克":8,"雷鬼":2,"拉丁流行":7};
