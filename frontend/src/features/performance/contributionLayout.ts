import type { Contribution } from "./api";

type Rect = {x:number;y:number;w:number;h:number};
export type ContributionTile = Rect & {item:Contribution;share:number};

/**
 * Binary treemap: split the remaining rectangle by absolute P&L along its
 * longest side. No minimum tile area (which would falsify the relative sizes).
 * A zero contribution has zero area; the details list still includes it.
 */
export function layoutContributions(items:readonly Contribution[],width:number,height:number):ContributionTile[] {
  if(!Number.isFinite(width)||!Number.isFinite(height)||width<=0||height<=0) return [];
  const weighted=items.map(item=>({item,weight:Math.abs(Number(item.pnl))}))
    .filter(it=>Number.isFinite(it.weight)&&it.weight>0)
    .sort((a,b)=>b.weight-a.weight||a.item.holding_id.localeCompare(b.item.holding_id));
  if(!weighted.length) return [];
  const max=weighted[0].weight;
  // Normalize before adding so even unusually large finite weights do not overflow.
  const values=weighted.map(it=>({...it,weight:it.weight/max})).filter(it=>it.weight>0);
  const total=values.reduce((sum,it)=>sum+it.weight,0);
  const result:ContributionTile[]=[];
  function partition(group:typeof values,rect:Rect,sum:number) {
    if(group.length===1) {
      result.push({...rect,item:group[0].item,share:group[0].weight/total});
      return;
    }
    let index=1,first=group[0].weight;
    while(index<group.length-1 && Math.abs(first+group[index].weight-sum/2)<Math.abs(first-sum/2)) {
      first+=group[index].weight;index++;
    }
    const right=group.slice(index);
    const remainder=right.reduce((acc,it)=>acc+it.weight,0);
    const proportion=first/(first+remainder);
    if(rect.w>=rect.h) {
      const cut=rect.w*proportion;
      partition(group.slice(0,index),{...rect,w:cut},first);
      partition(right,{...rect,x:rect.x+cut,w:rect.w-cut},remainder);
    } else {
      const cut=rect.h*proportion;
      partition(group.slice(0,index),{...rect,h:cut},first);
      partition(right,{...rect,y:rect.y+cut,h:rect.h-cut},remainder);
    }
  }
  partition(values,{x:0,y:0,w:width,h:height},total);
  return result;
}
