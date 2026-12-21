"use client";
import {useEffect,useState,type FormEvent,type ReactNode} from "react";
import css from "./LocalRoom.module.css";

type Me={user?:string;uid?:number;claim?:boolean};
const invitation="soul.claim";
async function session(action?:string,username="",password=""):Promise<Me>{
  const token=sessionStorage.getItem(invitation)||"";
  const r=await fetch("/api/v1/inspiration/vocal-account",{
    cache:"no-store",method:action?"POST":"GET",
    headers:{"X-Soul-Client":"studio","X-Arrangement-Pass":token,"Content-Type":"application/json"},
    body:action?JSON.stringify({action,username,password}):undefined
  });
  const data=await r.json();
  if(!r.ok)throw Error(typeof data.detail==="string"?data.detail:"请检查用户名与密码。");
  return data;
}
export function AccountGate({children,trial=false}:{children:ReactNode;trial?:boolean}){
  const [me,set]=useState<Me>(),[error,fail]=useState(""),[pending,wait]=useState(false);
  const [signup,register]=useState(false),[name,rename]=useState(""),[password,change]=useState("");
  useEffect(()=>{
    const pass=!trial&&new URLSearchParams(location.hash.slice(1)).get("local");
    if(pass&&/^[\w-]{32}$/.test(pass)){
      sessionStorage.setItem(invitation,pass);
      history.replaceState(history.state,"",location.pathname+location.search);
    }
    void session().then(data=>{
      set(data);register(!!data.claim||(trial&&!localStorage.getItem("soul.visited")));
      if(!data.claim)sessionStorage.removeItem(invitation);
    }).catch(()=>fail(trial?"暂时连不上体验工作台，请重新扫描邀请二维码。":"暂时连不上作品库，请确认工作台仍在运行，稍后再试。"));
  },[trial]);
  async function submit(e:FormEvent){
    e.preventDefault();if(pending)return;
    wait(true);fail("");
    try{
      const info=await session(signup?"register":"login",name,password);
      if(trial)localStorage.setItem("soul.visited","1");
      change("");sessionStorage.removeItem(invitation);
      if(sessionStorage.getItem("soul.uid")!==String(info.uid))sessionStorage.removeItem("soulcomposer.vocal.v1");
      sessionStorage.setItem("soul.uid",String(info.uid));
      set(info);
    }catch(e){fail(e instanceof Error?e.message:"登录失败，请重试。")}
    finally{wait(false)}
  }
  async function logout(){
    try{
      await session("logout");sessionStorage.removeItem("soulcomposer.vocal.v1");
      sessionStorage.removeItem("soul.uid");location.reload();
    }catch{fail("未能退出，请检查连接后重试。")}
  }
  if(!me)return <p className={css.login}>{error||"正在打开作品库…"}</p>;
  if(me.user)return <>
    <div className={css.identity}><span>{me.user} 的工作台</span>
      {me.claim&&<small>领取旧作请退出后用目标账号登录。</small>}
      {error&&<small>{error}</small>}<button type="button" onClick={()=>void logout()}>退出登录</button>
    </div>
    {children}
  </>;
  return <form className={css.login} onSubmit={submit}>
    {trial&&<strong style={{color:"#694e99",fontSize:14}}>声律工坊　·　邀请体验</strong>}
    <h1>{signup?(trial?"写一首自己的歌":"创建你的账号"):"回到我的歌"}</h1>
    <p>{trial?"选一首参考歌，哼一小段旋律，听两个版本。登录后可以随时回听，接着录唱。":me.claim?"首次注册或登录，会将这台 Mac 上原有的作品收进你的私人歌库。":"登录后可回听每一版，继续写词或录唱。"}</p>
    <label>用户名<input required minLength={2} maxLength={32} autoComplete="username" value={name} onChange={e=>rename(e.target.value)} placeholder="至少两个字"/></label>
    <label>密码<input required minLength={8} maxLength={128} type="password" autoComplete={signup?"new-password":"current-password"}
       value={password} onChange={e=>change(e.target.value)} placeholder="至少 8 位"/></label>
    {error&&<p role="alert">{error}</p>}
    <button type="submit" disabled={pending}>{pending?"请稍等…":signup?"注册并进入":"登录"}</button>
    <button type="button" onClick={()=>{register(!signup);fail("")}}>{signup?"已有账号，去登录":"第一次来，创建账号"}</button>
    {trial&&<small style={{color:"#6c6574",lineHeight:1.7}}>体验费用由邀请人承担。请使用独立密码。作品保存在邀请人的电脑上，创作素材会按需交给云端模型处理，请只使用有权分享的内容。</small>}
  </form>;
}
