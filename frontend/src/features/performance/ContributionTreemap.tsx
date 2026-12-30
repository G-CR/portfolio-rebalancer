import { useEffect, useRef, useState } from "react";
import { motion, useReducedMotion } from "motion/react";
import { decimalSign, formatSignedAmount } from "../analytics/format";
import type { Contribution } from "./api";
import { layoutContributions } from "./contributionLayout";
import styles from "./ContributionTreemap.module.css";

function label(item:Contribution) { return item.name || item.symbol; }
function amount(item:Contribution) { return formatSignedAmount(item.pnl,2); }
function shareText(share:number) { return share>0 && share<0.001 ? "<0.1%" : (share*100).toFixed(1)+"%"; }
function tone(item:Contribution) { return decimalSign(item.pnl)>0?styles.gain:decimalSign(item.pnl)<0?styles.loss:styles.flat; }

export function ContributionTreemap({items,period=""}:{items:Contribution[];period?:string}) {
  const reduced=useReducedMotion();
  const frame=useRef<HTMLDivElement>(null);
  const [size,setSize]=useState({width:360,height:260});
  const [selection,setSelection]=useState<{period:string;id:string}|null>(null);
  const selected=selection?.period===period?selection.id:null;
  const hasTiles=items.some(item=>Number.isFinite(Number(item.pnl))&&Math.abs(Number(item.pnl))>0);
  useEffect(()=>{
    const node=frame.current;
    if(!node) return;
    const measure=()=>{
      const {width,height}=node.getBoundingClientRect();
      if(width>0&&height>0) setSize(old=>old.width===width&&old.height===height?old:{width,height});
    };
    measure();
    if(typeof ResizeObserver==="undefined") return;
    const observer=new ResizeObserver(measure);
    observer.observe(node);
    return ()=>observer.disconnect();
  },[hasTiles]);
  const tiles=layoutContributions(items,size.width,size.height);
  const shares=new Map(tiles.map(t=>[t.item.holding_id,t.share]));
  const chosen=items.find(item=>item.holding_id===selected);
  return <div className={styles.root}>
    <p className={styles.legend}>面积 · 绝对盈亏金额占比 <span>点击方块查看明细</span></p>
    {tiles.length>0?<div ref={frame} className={styles.frame} role="group" aria-label="标的收益贡献矩形树图">
      {tiles.map(t=>{
        const item=t.item,full=t.w>=104&&t.h>=100,showAmount=t.w>=92&&t.h>=54,showSymbol=t.w>=43&&t.h>=24;
        const description=label(item)+" "+item.symbol+" "+amount(item)+" 元，占比 "+shareText(t.share);
        return <motion.button type="button" layout={!reduced} initial={false} transition={{duration:reduced?0:.22,ease:[.22,1,.36,1]}} key={item.holding_id} data-holding={item.holding_id}
          aria-label={description} title={description} aria-pressed={selected===item.holding_id}
          className={styles.tile+" "+tone(item)+(full?" "+styles.full:showSymbol?" "+styles.compact:"")}
          style={{left:(t.x/size.width*100)+"%",top:(t.y/size.height*100)+"%",width:(t.w/size.width*100)+"%",height:(t.h/size.height*100)+"%"}}
          onClick={()=>setSelection(selected===item.holding_id?null:{period,id:item.holding_id})}>
          {full&&<span className={styles.name}>{label(item)}</span>}
          {showSymbol&&<small className={styles.symbol}>{item.symbol}</small>}
          {showAmount&&<strong className={styles.amount}>{amount(item)}</strong>}
          {full&&<span className={styles.share}>{shareText(t.share)}</span>}
        </motion.button>;
      })}
    </div>:<div className={styles.empty}>{items.length?"本区间无非零盈亏贡献":"本区间无标的贡献"}</div>}
    {chosen&&<div className={styles.selection} role="status">
      <div><strong>{label(chosen)}</strong><small>{chosen.symbol} · 占比 {shareText(shares.get(chosen.holding_id)??0)}</small></div>
      <strong className={tone(chosen)}>{amount(chosen)} 元</strong>
    </div>}
    {items.length>0&&<details className={styles.details}>
      <summary>查看全部 {items.length} 个标的明细</summary>
      <ul>{[...items].sort((a,b)=>Math.abs(Number(b.pnl))-Math.abs(Number(a.pnl))).map(item=><li key={item.holding_id}>
        <span>{label(item)}（{item.symbol}）</span>
        <span className={tone(item)}>{amount(item)} 元 <small>{shareText(shares.get(item.holding_id)??0)}</small></span>
      </li>)}</ul>
    </details>}
  </div>;
}
