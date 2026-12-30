import { render, screen } from "@testing-library/react";
import { AnimatedValue, animationInput } from "../src/components/AnimatedValue/AnimatedValue";
import { PreviewProgress } from "../src/features/rebalance/PreviewProgress";

describe("A+ motion display",()=>{
  it("preserves formatted digits, sign, grouping, and units",()=>{
    expect(animationInput("−1,234.56")).toEqual({value:1234.56,prefix:"−",suffix:"",digits:2});
    expect(animationInput("+1.23%")).toEqual({value:1.23,prefix:"+",suffix:"%",digits:2});
    expect(animationInput("±0.00")?.prefix).toBe("±");
  });
  it("does not convert missing or unsafe precision into a number",()=>{
    expect(animationInput("—")).toBeNull();
    expect(animationInput("••••••")).toBeNull();
    expect(animationInput("900,719,925,474,099.99")).toBeNull();
    expect(animationInput("0.12345678901234567")).toBeNull();
  });
  it("keeps exact, readable text and masks private data immediately",()=>{
    const {rerender}=render(<AnimatedValue text="−1,234.56"/>);
    expect(screen.getByText("−1,234.56")).toBeInTheDocument();
    rerender(<AnimatedValue text="••••"/>);
    expect(screen.getByText("••••")).toBeInTheDocument();
    expect(screen.queryByText("−1,234.56")).not.toBeInTheDocument();
    rerender(<AnimatedValue text="—"/>);
    expect(screen.getByText("—")).toBeInTheDocument();
  });
  it("reflects worker states without fabricated percentages",()=>{
    const {rerender}=render(<PreviewProgress stage="queued"/>);
    expect(screen.getByRole("status")).toHaveTextContent("正在排队测算");
    expect(screen.getByRole("listitem",{current:"step"})).toHaveTextContent("排队");
    rerender(<PreviewProgress stage="refreshing"/>);
    expect(screen.getByRole("status")).toHaveTextContent("正在刷新行情");
    expect(screen.getByRole("listitem",{current:"step"})).toHaveTextContent("刷新行情");
    rerender(<PreviewProgress stage="calculating"/>);
    expect(screen.getByRole("listitem",{current:"step"})).toHaveTextContent("计算方案");
    rerender(<PreviewProgress stage="succeeded"/>);
    expect(screen.getByRole("status")).toHaveTextContent("测算完成");
    expect(screen.getByRole("listitem",{current:"step"})).toHaveTextContent("完成");
    expect(screen.queryByRole("progressbar")).not.toBeInTheDocument();
  });
});