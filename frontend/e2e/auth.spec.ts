import { expect, test } from "@playwright/test";
import { seedPortfolio } from "./fixtures/portfolio";

test("mobile private portfolio stays hidden until authenticated",async({page})=>{
  await seedPortfolio(page);
  let signedIn=false;
  await page.route("**/api/auth/session",route=>route.fulfill({json:{enabled:true,authenticated:signedIn}}));
  await page.route("**/api/auth/login",async route=>{
    const valid=route.request().headers()["authorization"]==="Basic dGVzdC1vd25lcjp0ZXN0LXBhc3M=";
    if(!valid)return route.fulfill({status:403,json:{detail:{code:"INVALID_CREDENTIALS",message:"Invalid"}}});
    signedIn=true;
    return route.fulfill({json:{enabled:true,authenticated:true}});
  });
  await page.route("**/api/auth/logout",route=>{signedIn=false;return route.fulfill({status:204});});
  await page.setViewportSize({width:390,height:844});
  await page.goto("/performance");
  await expect(page.getByRole("heading",{name:"欢迎回来"})).toBeVisible();
  await expect(page.getByRole("heading",{name:"收益分析"})).toHaveCount(0);
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth)).toBe(true);
  await page.getByLabel("用户名").fill("test-owner");
  await page.getByLabel("密码",{exact:true}).fill("wrong");
  await page.getByRole("button",{name:"登录",exact:true}).click();
  await expect(page.getByRole("alert")).toContainText("用户名或密码不正确");
  await page.getByLabel("密码",{exact:true}).fill("test-pass");
  await page.getByRole("checkbox",{name:"记住此设备 30 天"}).check();
  await page.getByRole("button",{name:"登录",exact:true}).click();
  await expect(page.getByRole("button",{name:"退出登录"})).toBeVisible();
  await page.getByRole("button",{name:"退出登录"}).click();
  await expect(page.getByRole("heading",{name:"欢迎回来"})).toBeVisible();
});
