import type { indexTopics } from "./curated-index";

export type Index = ReturnType<typeof indexTopics>;
export type Mark = {
  key: string; depth: number; color: string; line: string; hit: string;
  x: number; y: number; end: number;
};
const point = (r: number, a: number) => [r * Math.cos(a), r * Math.sin(a)];
const arc = (r: number, a: number, b: number) =>
  "A" + r + " " + r + " 0 " + (Math.abs(b-a) > Math.PI ? 1 : 0) + " " + (b>a ? 1 : 0) + " " + point(r,b);

export function radial(index: Index, focus: string | null) {
  const {positions} = index;
  const roots = [...positions.keys()].filter(k => !positions.get(k)!.parent);
  const first = focus ? positions.get(focus)!.children : roots;
  const weights = new Map<string, number>();
  let levels = 1;
  function measure(k: string, depth: number): number {
    levels = Math.max(levels, depth);
    const count = positions.get(k)!.children.reduce((s,c) => s + measure(c,depth+1),0) || 1;
    weights.set(k,count);
    return count;
  }
  first.forEach(k => measure(k,1));
  const step = 265 / levels;
  const marks: Mark[] = [];
  const offsets = new Map<string,number>();
  function draw(keys: string[], start: number, stop: number, depth: number) {
    const sum = keys.reduce((s,k) => s + weights.get(k)!,0);
    let a = start;
    for (const key of keys) {
      const item = positions.get(key)!;
      const b = a + (stop-start)*weights.get(key)!/sum;
      const mid = (a+b)/2;
      const inner = 64 + (depth-1)*step;
      const outer = inner + step;
      const r = outer - Math.min(10,step/3);
      const gap = Math.min(3/r,(b-a)*0.12);
      const [x,y] = point(r,mid);
      const color = roots.indexOf(item.path[0])%2 ? "#258777" : "#386ba1";
      const hit = "M"+point(outer,a)+arc(outer,a,b)+"L"+point(inner,b)+arc(inner,b,a)+"Z";
      const line = "M"+point(depth===1?64:r-step,mid)+"L"+[x,y]+"M"+point(r,a+gap)+arc(r,a+gap,b-gap);
      offsets.set(key,marks.length);
      const mark = {key,depth,color,line,hit,x,y,end:0};
      marks.push(mark);
      draw(item.children,a,b,depth+1);
      mark.end = marks.length;
      a=b;
    }
  }
  // Leave a narrow seam so a single child still has a drawable SVG arc.
  draw(first,-Math.PI/2,1.5*Math.PI-0.006,1);
  function highlight(key: string) {
    const start = offsets.get(key);
    if (start === undefined) return [];
    const ancestors = positions.get(key)!.path.slice(0,-1).filter(k=>offsets.has(k));
    return [...ancestors.map(k=>marks[offsets.get(k)!]),...marks.slice(start,marks[start].end)];
  }
  return {marks,first,highlight};
}

export function branchCards(index: Index, marks: Mark[]) {
  const seen = new Set<string>();
  return marks.filter(({key}) => {
    const {children,node} = index.positions.get(key)!;
    if (children.length || seen.has(node.id)) return false;
    seen.add(node.id);
    return true;
  });
}
