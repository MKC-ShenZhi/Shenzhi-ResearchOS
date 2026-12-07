"use client";

import Link from "next/link";
import { Map as MapIcon, X } from "lucide-react";
import { useMemo, useRef, useState } from "react";
import { radial, type Index } from "../radial";
import { useTopicTree } from "../topic-map-data";

function PathDiagram({ tree, position }: { tree: Index; position: string }) {
  const plot = useMemo(() => radial(tree, null), [tree]);
  const background = useMemo(() => {
    const paths = new Map<string, string[]>();
    for (const mark of plot.marks) {
      if (!paths.has(mark.color)) paths.set(mark.color, []);
      paths.get(mark.color)!.push(mark.line);
    }
    return [...paths].map(([color, lines]) => (
      <path key={color} d={lines.join(" ")} stroke={color} opacity={0.17} />
    ));
  }, [plot]);
  const path = tree.positions.get(position)!.path;
  const selected = plot.marks.filter(mark => path.includes(mark.key));
  const last = selected[selected.length - 1];
  if (!last) return null;
  return (
    <div className="grid items-center gap-4 md:grid-cols-[minmax(0,3fr)_minmax(12rem,2fr)]">
      <svg viewBox="-345 -345 690 690" role="img" aria-label="完整主题地图，已高亮当前路径"
        className="mx-auto max-h-[60vh] w-full" fill="none">
        {background}
        {selected.map(mark => (
          <path key={mark.key} d={mark.line} stroke={mark.color} strokeWidth="5" strokeLinecap="round" />
        ))}
        <circle r="62" fill="#f8fafc" stroke="#cbd5e1" />
        <text textAnchor="middle" y="7" fill="#183552" fontSize="21">主题总览</text>
        {selected.map((mark, i) => (
          <g key={mark.key} transform={`translate(${mark.x} ${mark.y})`}>
            <title>{tree.positions.get(mark.key)!.node.nameZh}</title>
            <circle r="14" fill={mark.color} stroke="white" strokeWidth="2" />
            <text textAnchor="middle" y="6" fill="white" fontSize="17">{i+1}</text>
          </g>
        ))}
        <circle cx={last.x} cy={last.y} r="19" stroke={last.color} strokeWidth="2" />
      </svg>
      <ol className="space-y-3 text-sm">
        {selected.map((mark,i) => {
          const node = tree.positions.get(mark.key)!.node;
          return <li key={mark.key} className="flex items-center gap-3 last:font-semibold">
            <span className="grid size-6 shrink-0 place-items-center rounded-full text-xs text-white"
              style={{backgroundColor:mark.color}}>{i+1}</span>
            {node.nameZh || node.nameEn || node.id}
          </li>;
        })}
      </ol>
    </div>
  );
}

export function TopicPath({id, name, occurrence}: {
  id: string; name: string; occurrence: string | null;
}) {
  const {data: tree, isError, refetch} = useTopicTree();
  const dialog = useRef<HTMLDialogElement>(null);
  const [open, setOpen] = useState(false);
  const [choice, setChoice] = useState("");
  const locations = useMemo(() => tree?.byTopic.get(id) ?? [], [tree, id]);
  const current = [choice, occurrence].find(k => k && locations.includes(k)) || locations[0];
  const label = (key: string) => tree!.positions.get(key)!.path.map(k => {
    const node = tree!.positions.get(k)!.node;
    return node.nameZh || node.nameEn || node.id;
  }).join("  ›  ");
  const position = tree?.positions.get(current);
  const focus = position?.children.length ? current : position?.parent;
  const branch = "/knowledge/topics?map=1" + (focus ? "&focus=" + encodeURIComponent(focus) : "");
  const path = current ? label(current) : isError ? "路径加载失败" : tree ? "暂无对应路径" : "正在定位…";

  return (
    <div className="ml-auto flex min-w-0 max-w-full items-center justify-end gap-2 text-sm text-muted-foreground sm:max-w-[75%]">
      <span className="min-w-0 break-words text-right leading-5" title={path}>{path}</span>
      <button type="button" aria-haspopup="dialog" aria-label="查看主题地图" title="查看主题地图"
        className="inline-flex shrink-0 items-center gap-1.5 rounded-lg border border-line px-3 py-1.5 text-primary hover:bg-primary/5"
        onClick={() => {setOpen(true); dialog.current?.showModal();}}>
        <MapIcon className="size-4" />地图
      </button>
      <dialog ref={dialog} aria-labelledby="topic-map-title" onClose={() => setOpen(false)}
        onClick={e => {if (e.target === dialog.current) dialog.current?.close();}}
        className="m-auto max-h-[90dvh] w-[min(900px,94vw)] max-w-none overflow-y-auto overscroll-contain rounded-3xl bg-white p-0 text-foreground shadow-xl backdrop:bg-slate-950/40">
        <div className="p-5 sm:p-7">
          <div className="flex items-center justify-between gap-4">
            <h2 id="topic-map-title" className="text-lg font-semibold">主题地图 · {name}</h2>
            <button type="button" aria-label="关闭地图" className="rounded-full p-2 hover:bg-slate-100"
              onClick={() => dialog.current?.close()}><X className="size-5" /></button>
          </div>
          {locations.length > 1 && <label className="mt-3 block text-sm">
            所属路径（{locations.length}）
            <select className="mt-2 block w-full rounded-lg border border-line bg-white p-2"
              value={current} onChange={e => setChoice(e.target.value)}>
              {locations.map((k,i) => <option key={k} value={k}>{i+1}. {label(k)}</option>)}
            </select>
          </label>}
          {open && tree && current ? <PathDiagram tree={tree} position={current} /> :
            <p className="py-8">{path} {isError && <button onClick={() => void refetch()}>重试</button>}</p>}
          <div className="mt-3 flex justify-end border-t border-line pt-4">
            <Link href={branch} className="text-sm font-medium text-primary hover:underline">
              {current ? "在主题地图中查看分支" : "打开主题地图"}
            </Link>
          </div>
        </div>
      </dialog>
    </div>
  );
}
