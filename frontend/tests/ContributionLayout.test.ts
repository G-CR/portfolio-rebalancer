import { layoutContributions } from "../src/features/performance/contributionLayout";

const positions=[
  {holding_id:"a",name:"A",symbol:"A",pnl:"-50"},
  {holding_id:"b",name:"B",symbol:"B",pnl:"35"},
  {holding_id:"c",name:"C",symbol:"C",pnl:"10"},
  {holding_id:"d",name:"D",symbol:"D",pnl:"5"},
  {holding_id:"e",name:"E",symbol:"E",pnl:"0"},
];

describe("contribution treemap layout",()=>{
  it.each([[320,240],[900,320],[240,320]])("tiles the rectangle using absolute money at %i x %i",(width,height)=>{
    const tiles=layoutContributions(positions,width,height);
    expect(tiles).toHaveLength(4);
    expect(tiles.map(t=>t.item.holding_id)).toEqual(["a","b","c","d"]);
    expect(tiles.reduce((sum,t)=>sum+t.w*t.h,0)).toBeCloseTo(width*height,6);
    for(const tile of tiles){
      expect(tile.w*tile.h/(width*height)).toBeCloseTo(Math.abs(Number(tile.item.pnl))/100,9);
      expect(tile.x).toBeGreaterThanOrEqual(0);
      expect(tile.y).toBeGreaterThanOrEqual(0);
      expect(tile.x+tile.w).toBeLessThanOrEqual(width+1e-8);
      expect(tile.y+tile.h).toBeLessThanOrEqual(height+1e-8);
      for(const other of tiles.filter(t=>t!==tile)){
        const overlap=Math.min(tile.x+tile.w,other.x+other.w)-Math.max(tile.x,other.x);
        const overlapY=Math.min(tile.y+tile.h,other.y+other.h)-Math.max(tile.y,other.y);
        expect(overlap<=1e-8||overlapY<=1e-8).toBe(true);
      }
    }
  });
  it("does not invent area for zero or unavailable values",()=>{
    expect(layoutContributions([{...positions[0],pnl:"0"},{...positions[1],pnl:"-0.00"}],320,240)).toEqual([]);
    expect(layoutContributions([],320,240)).toEqual([]);
  });
  it("fills the plot for a single nonzero contribution",()=>{
    const [tile]=layoutContributions([positions[0],positions[4]],320,240);
    expect(tile).toMatchObject({x:0,y:0,w:320,h:240,share:1});
  });
});
