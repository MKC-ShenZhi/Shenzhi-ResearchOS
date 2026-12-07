"use client";

import Link from "next/link";
import { redirect, useRouter, useSearchParams } from "next/navigation";
import { useMemo, useState } from "react";
import { mapDetailHref, mapCardTopic, useTopicTree } from "./topic-map-data";
import { TopicCard } from "./topic-card";
import { ArrowLeft } from "lucide-react";
import type { Topic } from "@/clients/knowledge/curated";
import { radial, branchCards, type Index } from "./radial";

const button = "rounded-full border border-line px-4 py-2 text-sm hover:bg-slate-100 disabled:opacity-40";
const title = (n: Topic) => n.nameZh || n.nameEn || n.id;
function url(base: string, focus = "") {
  const p = new URLSearchParams(base);
  p.set("map","1");
  if (focus) p.set("focus",focus);
  return "/knowledge/topics?"+p;
}
function Retry({retry}:{retry:()=>void}) {
  return <div role="alert" className="p-6">加载失败，请检查服务连接。 <button className={button} onClick={retry}>重新加载</button></div>;
}
export function TopicMap() {
  const params = useSearchParams();
  const base = new URLSearchParams(params.toString());
  for (const k of ["map","focus","leaf","page"]) base.delete(k);
  const home = "/knowledge/topics"+(base.size?"?"+base:"");
  const tree = useTopicTree();
  const focus = params.get("focus") || "";
  const leaf = params.get("leaf") || "";
  const index = tree.data;
  const legacy = index?.positions.get(leaf);
  if (legacy) redirect(mapDetailHref(legacy.node.id, leaf, url(base.toString(), focus)));
  return <main className="min-h-screen bg-background px-4 py-6 text-ink md:px-8">
    <div className="mx-auto max-w-[1440px]">
      <Link href={home} className="inline-flex items-center gap-2 text-sm text-muted"><ArrowLeft size={16}/>主题广场</Link>
      {tree.isPending ? <p role="status">正在加载主题地图…</p> : !index ? <Retry retry={tree.refetch}/> :
       !index.positions.size ? <p>暂无可浏览的主题</p> :
       (focus && !index.positions.has(focus)) || (leaf && !index.positions.has(leaf)) ?
       <Link className="block p-6" href={url(base.toString())}>目录位置已失效，返回总览</Link> :
       <Atlas key={focus} index={index} base={base.toString()} focus={focus}/>}
    </div>
  </main>;
}

function Atlas({index,base,focus}:{index:Index;base:string;focus:string}) {
  const router = useRouter();
  const [hot,setHot] = useState("");
  const [query,setQuery] = useState("");
  const [limit,setLimit] = useState(36);
  const overview = !focus;
  const [branchPanel,setPanel] = useState<"both"|"map"|"cards">("both");
  const panel = overview ? "map" : branchPanel;
  const plot = useMemo(()=>radial(index,focus||null),[index,focus]);
  const cards = useMemo(()=>branchCards(index,plot.marks),[index,plot]);
  const item = (k:string)=>index.positions.get(k)!;
  const name = (k:string)=>title(item(k).node);
  const path = (k:string)=>k?item(k).path:[];
  const href = (k:string)=>item(k).children.length?url(base,k):mapDetailHref(item(k).node.id,k,url(base,focus));
  const active = hot || focus;
  const visible = useMemo(()=>{
    const q=query.trim().toLowerCase();
    return q?cards.filter(({key})=>{
      const n=index.positions.get(key)!.node;
      return [n.nameZh,n.nameEn,n.id].some(s=>s?.toLowerCase().includes(q));
    }):cards;
  },[cards,index,query]);
  // Keep the thousands of static hit regions mounted across pointer moves.
  const drawing = useMemo(()=>plot.marks.map(m=>{
    const entry=index.positions.get(m.key)!;
    return <a key={m.key} tabIndex={-1} aria-label={title(entry.node)}
      href={entry.children.length?url(base,m.key):mapDetailHref(entry.node.id,m.key,url(base,focus))}
      onMouseEnter={()=>setHot(m.key)}>
      <path d={m.hit} fill="transparent"/>
      <path pointerEvents="none" d={m.line} stroke={m.color} strokeOpacity={m.depth===1?1:0.58} strokeWidth={m.depth===1?3:1.15} fill="none"/>
    </a>;
  }),[plot,index,base,focus]);
  const labels=plot.marks.filter(m=>hot?path(hot).includes(m.key):m.depth===1);
  const height=Math.max(overview ? 680 : 750,32*Math.max(...[-1,1].map(side=>labels.filter(m=>(m.x<0?-1:1)===side).length))+60);
  function labelColumn(side:number) {
    const col=labels.filter(m=>(m.x<0?-1:1)===side).sort((a,b)=>a.y-b.y);
    let prev=-height/2;
    return col.map((m,i)=>{
      const y=Math.min(height/2-30-(col.length-i-1)*32,Math.max(prev+32,m.y));
      prev=y;
      const t=name(m.key);
      return <a key={m.key} href={href(m.key)} onMouseEnter={()=>setHot(m.key)} aria-label={t}>
        <title>{t}</title>
        <path d={"M"+[m.x,m.y]+"L"+[side*343,y]} stroke={m.color} strokeWidth="1" fill="none" pointerEvents="none"/>
        <text x={side*350} y={y+6} textAnchor={side<0?"end":"start"} fontSize="19" fontWeight="600" fill={m.color}>{t.length>9?t.slice(0,8)+"…":t}</text>
      </a>;
    });
  }
  return <>
    <div className="my-5 flex flex-wrap items-center justify-between gap-3">
      <h1 className="text-2xl font-semibold">主题地图</h1>
      {!overview && <div className="flex gap-2">{(["both","map","cards"] as const).map((p,i)=><button key={p} aria-pressed={panel===p} className={button+" aria-pressed:bg-slate-800 aria-pressed:text-white"} onClick={()=>setPanel(p)}>{["分栏","仅地图","仅卡片"][i]}</button>)}</div>}
    </div>
    <nav aria-label="当前分支" className="mb-4 flex flex-wrap items-center gap-2 text-sm text-muted">
      <Link href={url(base)}>全部方向</Link>{path(focus).map(k=><span key={k}> / <Link href={url(base,k)}>{name(k)}</Link></span>)}
    </nav>
    <div className={"grid items-start gap-5 "+(panel==="both"?"lg:grid-cols-[minmax(0,1fr)_min(380px,calc((100%_-_2rem)/3))] xl:grid-cols-[minmax(0,1fr)_min(380px,calc((100%_-_2.5rem)/3))]":"")}>
      {panel!=="cards" && <section className="rounded-3xl border border-line bg-card p-4 shadow-sm" onMouseLeave={()=>setHot("")}>
        <div className="flex items-center justify-between text-sm text-muted"><span>悬停查看路径 · 点击深入</span>
          {focus && <Link className={button} href={url(base,item(focus).parent||"")}>返回上级</Link>}
        </div>
        <svg onClick={e=>{
          if (e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;
          const target=(e.target as Element).closest("a")?.getAttribute("href");
          if (target) { e.preventDefault(); router.push(target); }
        }} className={overview ? "mx-auto w-full max-h-[78vh]" : "mx-auto w-full max-h-[68vh]"} viewBox={[-540,-height/2,1080,height].join(" ")} aria-label="环形主题树" onMouseLeave={()=>setHot("")}>
          <g opacity={hot?0.15:1}>{drawing}</g>
          {hot && <g pointerEvents="none" fill="none">{plot.highlight(hot).map(m=><path key={m.key} d={m.line} stroke={m.color} strokeWidth={path(hot).includes(m.key)?4:1.6}/>)}</g>}
          <a href={url(base,focus?item(focus).parent||"":"")} onMouseEnter={()=>setHot("")}>
            <circle r={overview ? 74 : 63} fill="#f8fafc" stroke="#cbd5e1"/>
            <text textAnchor="middle" y="-4" fontSize={overview ? 22 : 19} fill="#183552">{focus?"返回上级":"主题总览"}</text>
            <text textAnchor="middle" y="22" fontSize={overview ? 18 : 16} fill="#64748b">{cards.length} 个主题</text>
          </a>
          {labelColumn(-1)}{labelColumn(1)}
        </svg>
        <div className="min-h-16 border-t border-slate-100 pt-3 text-sm">{active?path(active).map(name).join(" › "):"全部研究方向"}
        </div>
        <details><summary className="cursor-pointer text-sm text-muted">按名称进入下一级</summary>
          <div className="mt-3 flex flex-wrap gap-2">{plot.first.map(k=><Link className={button} key={k} href={href(k)}>{name(k)}</Link>)}</div>
        </details>
      </section>}
      {panel!=="map" && <section className={panel==="both" ? "mx-auto w-full min-w-0 max-w-[380px]" : "mx-auto w-full min-w-0 max-w-[1180px]"} onMouseLeave={()=>setHot("")}>
        <div className="mb-3 flex items-center justify-between gap-2"><h2 className="font-semibold">末级主题 · {visible.length}</h2>
          <input aria-label="搜索当前分支" placeholder="搜索当前分支" className="w-1/2 rounded-full border border-line bg-card px-4 py-2 text-sm" value={query} onChange={e=>{setQuery(e.target.value);setLimit(36);setHot("");}}/>
        </div>
        <div className="max-h-[72vh] overflow-y-auto pb-4 pt-1 [scrollbar-width:none]">
          {!visible.length && <p>当前分支没有匹配的主题</p>}
          <div className={"grid gap-4 xl:gap-5 " + (panel==="both" ? "grid-cols-1" : "md:grid-cols-2 xl:grid-cols-3")}>
            {visible.slice(0,limit).map(m=>{
              const n=item(m.key).node;
              const ancestors = path(m.key).slice(0,-1).map(name);
              return (
                <div key={m.key} className="min-w-0" onMouseEnter={()=>setHot(m.key)}
                  onFocus={()=>setHot(m.key)} onBlur={()=>setHot("")}>
                  <TopicCard
                    returnTo={url(base,focus)}
                    occurrence={m.key}
                    topic={mapCardTopic(n, ancestors)}
                  />
                </div>
              );
            })}
          </div>
          {visible.length>limit && <button className={button+" mt-4"} onClick={()=>setLimit(limit+36)}>加载更多</button>}
        </div>
      </section>}
    </div>
  </>;
}
