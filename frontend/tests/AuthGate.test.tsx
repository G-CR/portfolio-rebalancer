import { screen, waitFor, act } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { renderWithProviders } from "./testProviders";
import { AuthGate, useAuth } from "../src/features/auth/AuthGate";

function Workspace() {
  const auth=useAuth();
  return <div><p>私有持仓</p><button onClick={()=>void auth.logout()}>退出登录</button></div>;
}
it("holds workspace until login, remembers device, and clears it on logout",async()=>{
  const user=userEvent.setup();
  let authenticated=false, remember=false;
  renderWithProviders(<AuthGate><Workspace/></AuthGate>,{handlers:[
    http.get("/api/auth/session",()=>HttpResponse.json({enabled:true,authenticated})),
    http.post("/api/auth/login",async({request})=>{
      expect(request.headers.get("Authorization")).toBe("Basic dGVzdC1vd25lcjp0ZXN0LXBhc3M=");
      remember=(await request.json() as {remember:boolean}).remember;
      authenticated=true;
      return HttpResponse.json({enabled:true,authenticated:true});
    }),
    http.post("/api/auth/logout",()=>{authenticated=false;return new HttpResponse(null,{status:204})}),
  ]});
  await screen.findByRole("heading",{name:"欢迎回来"});
  expect(screen.queryByText("私有持仓")).not.toBeInTheDocument();
  await user.type(screen.getByLabelText("用户名"),"test-owner");
  await user.type(screen.getByLabelText("密码"),"test-pass");
  await user.click(screen.getByRole("checkbox",{name:"记住此设备 30 天"}));
  await user.click(screen.getByRole("button",{name:"登录"}));
  expect(await screen.findByText("私有持仓")).toBeInTheDocument();
  expect(remember).toBe(true);
  await user.click(screen.getByRole("button",{name:"退出登录"}));
  await screen.findByRole("heading",{name:"欢迎回来"});
  expect(screen.queryByText("私有持仓")).not.toBeInTheDocument();
});
it("a session check failure does not expose private workspace",async()=>{
  renderWithProviders(<AuthGate><Workspace/></AuthGate>,{handlers:[http.get("/api/auth/session",()=>new HttpResponse(null,{status:503}))]});
  expect(await screen.findByRole("button",{name:"重新连接"})).toBeInTheDocument();
  expect(screen.queryByText("私有持仓")).not.toBeInTheDocument();
});
it("when a protected request expires, the login screen replaces private content",async()=>{
  renderWithProviders(<AuthGate><Workspace/></AuthGate>,{handlers:[http.get("/api/auth/session",()=>HttpResponse.json({enabled:true,authenticated:true}))]});
  expect(await screen.findByText("私有持仓")).toBeInTheDocument();
  act(()=>{window.dispatchEvent(new CustomEvent("portfolio:auth-required"));});
  await waitFor(()=>expect(screen.queryByText("私有持仓")).not.toBeInTheDocument());
  expect(screen.getByRole("heading",{name:"欢迎回来"})).toBeInTheDocument();
});

it("opens password change, verifies fields and returns to login after success",async()=>{
  const user=userEvent.setup();
  let authenticated=true;
  let calls=0;
  function Account(){
    const auth=useAuth();
    return <button onClick={auth.changePassword}>修改密码</button>;
  }
  renderWithProviders(<AuthGate><Account/></AuthGate>,{handlers:[
    http.get("/api/auth/session",()=>HttpResponse.json({enabled:true,authenticated})),
    http.post("/api/auth/password",async({request})=>{
      calls++;
      expect(request.headers.get("Authorization")).toBe("Basic dGVzdC1vd25lcjp0ZXN0LXBhc3M=");
      expect(await request.json()).toEqual({new_password:"Test-new-password",confirm_password:"Test-new-password"});
      authenticated=false;
      return new HttpResponse(null,{status:204});
    })
  ]});
  await user.click(await screen.findByRole("button",{name:"修改密码"}));
  await user.type(screen.getByLabelText("用户名"),"test-owner");
  await user.type(screen.getByLabelText("当前密码"),"test-pass");
  await user.type(screen.getByLabelText("新密码",{exact:true}),"Test-new-password");
  await user.type(screen.getByLabelText("确认新密码"),"Wrong-new-password");
  await user.click(screen.getByRole("button",{name:"保存新密码"}));
  expect(await screen.findByRole("alert")).toHaveTextContent("两次输入的新密码不一致");
  expect(calls).toBe(0);
  await user.clear(screen.getByLabelText("确认新密码"));
  await user.type(screen.getByLabelText("确认新密码"),"Test-new-password");
  await user.click(screen.getByRole("button",{name:"保存新密码"}));
  await screen.findByRole("heading",{name:"欢迎回来"});
  expect(screen.getByRole("status")).toHaveTextContent("密码已修改");
  expect(calls).toBe(1);
});
