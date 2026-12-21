import type { ReactNode } from "react";

export function InspirationCard({ title, subtitle, active, symbol, children, className = "" }: { title: string; subtitle: string; active: boolean; symbol: string; children: ReactNode; className?: string }) {
  return <section className={`inspiration-card ${active ? "card-lit" : ""} ${className}`} aria-label={title}>
    <div className="card-heading"><div className="card-title"><span className="card-symbol" aria-hidden="true">{symbol}</span><div><h2>{title}</h2><p>{subtitle}</p></div></div><span className="lit-state" aria-label={`${title}${active ? "已点亮" : "未点亮"}`}><i />{active ? "已点亮" : "待加入"}</span></div>
    {children}
  </section>;
}
