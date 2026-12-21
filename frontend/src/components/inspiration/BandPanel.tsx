import { PART_NAME, PARTS, PLAYING, ROOTS, keyLabel, bandProblem, ARCS, SPACES, TEXTURES, hasGuitar, initialPerformance } from "@/lib/band";
import { useState } from "react";
import { Art, Icon, rooms } from "../StudioArt";
import { describeTake } from "@/lib/band";
import type { Part } from "@/lib/band";
import type { BandTake, BandSettings, PerformanceSettings } from "@/types/studio";

const sides = ["a","b"] as const;
type Props = {
  band: BandSettings; onChange:(next:BandSettings)=>void;
  disabled:boolean;
};

const shapes:Record<Part,string> = {
  acoustic:"M14 9l6-6 2 2-6 6c1 3-1 5-3 5-1 5-6 7-10 3S2 11 7 10c0-2 3-4 7-1ZM9 14a1.6 1.6 0 1 0 3.2 0 1.6 1.6 0 1 0-3.2 0M6 16l2 2",
  electric:"M13 10l7-7 2 2-7 7 3 1-2 2-4 1-4 6-5-3 2-4-3-3 5-1 3-5 1 4Zm-6 4 3 3",
  piano:"M2 5h20v14H2zM7 5v14m5-14v14m5-14v14M6 5v8h2V5m8 0v8h2V5",
  bass:"M12 11l8-9 2 1-2 4-6 6 2 2-3 1-2 4-5 2-4-5 2-4 4-1 1-3 3 2ZM6 16l2 2",
  drums:"M3 11c0-4 18-4 18 0s-18 4-18 0Zm0 0v7c0 4 18 4 18 0v-7M6 13l3 7 3-6 3 6 3-7M4 3l10 8M20 2 9 11",
};

export function BandSummary({band,disabled,onEdit}:{band:BandSettings;disabled:boolean;onEdit:()=>void}){
  return <button type="button" id="arrange" aria-label="调整副歌编曲" className="mix-summary" disabled={disabled} onClick={onEdit}>
    <span className="mix-label"><Icon name="tune" size={21}/>副歌编曲</span>
    <span className="take-caps">{sides.map(side=>{
      const take=band[side];
      const space=take.performance?.space??initialPerformance(side).space;
      return <span key={side}><span className="mini-space"><Art index={rooms[space]}/></span>
        <b>{side.toUpperCase()}</b>{describeTake(take)||"待配器"}</span>
    })}</span>
    <span className="mix-info">{band.key?keyLabel(band.key):"自动调性"}<i/>{band.bpm?band.bpm+" BPM":"自动速度"}</span>
    <span className="mix-edit">调整<Icon name="arrow" size={16}/></span>
  </button>
}
export function BandPanel({band,onChange,disabled}:Props) {
  const [current,setCurrent]=useState<"a"|"b">("a");
  const issue=bandProblem(band);
  function patch(side:"a"|"b",change:Partial<BandTake>){
    onChange({...band,[side]:{...band[side],...change}});
  }
  function perform(side:"a"|"b",change:Partial<PerformanceSettings>){
    patch(side,{performance:{...initialPerformance(side),...band[side].performance,...change}});
  }
  function toggle(side:"a"|"b",part:Part){
    const parts=band[side].parts;
    patch(side,{parts:PARTS.filter(p=>p===part?!parts.includes(p):parts.includes(p))});
  }
  return <section className="sound-console" aria-label="副歌编曲">
    <div className="common-settings">
      <label>调性<select aria-label="调性" disabled={disabled} value={band.key??""} onChange={e=>onChange({...band,key:e.target.value||null})}>
        <option value="">自动选调</option>
        {["Major","Minor"].map(mode=><optgroup label={mode==="Major"?"大调":"小调"} key={mode}>
          {ROOTS.map(r=>{const k=r+" "+mode;return <option key={k} value={k}>{keyLabel(k)}</option>;})}
        </optgroup>)}
      </select></label>
      <label>速度 BPM<input type="number" inputMode="numeric" min={40} max={200} step={1} disabled={disabled} placeholder="自动" value={band.bpm??""}
        onChange={e=>onChange({...band,bpm:e.target.value===""?null:Number(e.target.value)})}/></label>
      <button type="button" className="copy-track" disabled={disabled} onClick={()=>{onChange({...band,b:band.a});setCurrent("b")}}><Icon name="copy" size={15}/>复制 A 到 B</button>
    </div>
    <div className="take-switch">{sides.map(side=><button key={side} type="button" aria-pressed={current===side}
      onClick={()=>setCurrent(side)}>{side.toUpperCase()} 版</button>)}</div>
    <div className="takes-grid">{sides.map(side=>{
      const take=band[side], settings=take.performance??initialPerformance(side), prefix=side.toUpperCase()+" 版";
      return <section key={side} className={"take-console"+(side===current?" current":"")} aria-label={prefix+"配器"}>
        <div className="channel-head"><strong>{prefix}</strong>
          <div>{(["intimate","live"] as const).map(play=><button type="button" disabled={disabled} key={play}
            aria-label={prefix+(play==="live"?"现场":"轻奏")} aria-pressed={take.playing===play}
            onClick={()=>patch(side,{playing:play})}>{play==="live"?"现场":"轻奏"}</button>)}</div>
        </div>
        <div className="console-parts">{PARTS.map(part=>
          <button key={part} type="button" aria-pressed={take.parts.includes(part)} disabled={disabled}
            aria-label={prefix+PART_NAME[part]} onClick={()=>toggle(side,part)}>
            <svg viewBox="0 0 24 24" aria-hidden="true"><path d={shapes[part]}/></svg>
            <strong>{PART_NAME[part]}</strong><small>{PLAYING[part][take.playing==="live"?1:0]}</small>
          </button>)}</div>
        <h3>录音空间</h3>
        <div className="console-rooms">{(Object.keys(SPACES) as PerformanceSettings["space"][]).map(space=>
          <button type="button" key={space} aria-label={prefix+SPACES[space]} aria-pressed={settings.space===space}
            disabled={disabled} onClick={()=>perform(side,{space})}>
            <Art index={rooms[space]}/><span>{SPACES[space]}</span>
            {settings.space===space&&<i><Icon name="check" size={12}/></i>}
          </button>)}</div>
        <h3>情绪推进</h3>
        <div className="console-arcs">{(Object.keys(ARCS) as PerformanceSettings["arc"][]).map(arc=>
          <button type="button" key={arc} aria-label={prefix+ARCS[arc]} aria-pressed={settings.arc===arc}
            disabled={disabled} onClick={()=>perform(side,{arc})}>
            <svg aria-hidden="true" viewBox="0 0 108 28">{Array.from({length:27},(_,j)=>{
              const amp=arc==="lift"?(j<13?7:25):arc==="build"?6+j*.8:10;
              const height=amp*(.7+.28*Math.sin(j*1.45+1));
              return <rect key={j} x={j*4+1} y={27-height} width="2.6" height={height} rx="1.3"/>;
            })}</svg>{ARCS[arc]}
          </button>)}</div>
        <h3>演奏质感</h3>
        <div className="console-textures">{(Object.keys(TEXTURES) as (keyof typeof TEXTURES)[]).map(key=>{
          const missing=key==="fret_noise"&&!hasGuitar(take);
          return <button type="button" aria-label={prefix+TEXTURES[key]} aria-pressed={!missing&&settings[key]} key={key}
            disabled={disabled||missing} onClick={()=>perform(side,{[key]:!settings[key]})}>
            <i/>{missing?"仅吉他":TEXTURES[key]}</button>
        })}</div>
      </section>
    })}</div>
    {JSON.stringify(band.a)===JSON.stringify(band.b)&&<p className="field-note">两版相同，试着改变 B 版的录音空间。</p>}
    {issue&&<p className="form-error" role="alert">{issue}</p>}
  </section>;
}
