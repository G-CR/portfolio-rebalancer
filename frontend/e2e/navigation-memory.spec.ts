import { expect, test } from "@playwright/test";
import { seedPortfolio } from "./fixtures/portfolio";

const storageKey="portfolio.last-navigation.v1";

test("mobile remembers the last menu on reopening but honors explicit navigation",async({page})=>{
  await seedPortfolio(page);
  await page.setViewportSize({width:390,height:844});
  await page.goto("/");
  await expect(page.getByRole("heading",{name:"总览",exact:true})).toBeVisible();
  await page.getByRole("button",{name:"打开导航"}).click();
  await page.getByRole("link",{name:"收益分析"}).click();
  await expect(page).toHaveURL(/\/performance$/);
  await expect.poll(()=>page.evaluate(key=>localStorage.getItem(key),storageKey)).toBe("/performance");
  await page.goto("/");
  await expect(page).toHaveURL(/\/performance$/);
  await page.getByRole("button",{name:"打开导航"}).click();
  await expect(page.getByRole("link",{name:"收益分析"})).toHaveAttribute("aria-current","page");
  await page.getByRole("button",{name:"关闭导航"}).click();
  await page.goto("/history");
  await expect(page).toHaveURL(/\/history$/);
  await expect.poll(() => page.evaluate(key => localStorage.getItem(key), storageKey)).toBe("/history");
  await page.goto("/");
  await expect(page).toHaveURL(/\/history$/);
  await page.getByRole("button",{name:"打开导航"}).click();
  await page.getByRole("link",{name:"总览"}).click();
  await expect(page).toHaveURL(/\/$/);
  await expect(page.getByRole("heading",{name:"总览",exact:true})).toBeVisible();
  await expect.poll(()=>page.evaluate(key=>localStorage.getItem(key),storageKey)).toBe("/");
  await page.reload();
  await expect(page.getByRole("heading",{name:"总览",exact:true})).toBeVisible();
});

test("root opens remembered category only after login; deep links retain the query",async({page})=>{
  await seedPortfolio(page);
  let signedIn=false;
  await page.route("**/api/auth/session",route=>route.fulfill({json:{enabled:true,authenticated:signedIn}}));
  await page.route("**/api/auth/login",route=>{
    signedIn=true;
    return route.fulfill({json:{enabled:true,authenticated:true}});
  });
  await page.goto("/");
  await expect(page.getByRole("heading",{name:"欢迎回来"})).toBeVisible();
  await page.evaluate(key=>localStorage.setItem(key,"/holdings"),storageKey);
  await page.reload();
  await expect(page.getByRole("heading",{name:"欢迎回来"})).toBeVisible();
  await expect(page).toHaveURL(/\/$/);
  await page.getByLabel("用户名").fill("test-owner");
  await page.getByLabel("密码",{exact:true}).fill("test-pass");
  await page.getByRole("button",{name:"登录",exact:true}).click();
  await expect(page).toHaveURL(/\/holdings$/);
  await page.goto("/performance?tab=holdings");
  await expect(page).toHaveURL(/\/performance\?tab=holdings$/);
  // The URL is committed before authentication and the React route effect finish.
  await expect.poll(() => page.evaluate(key => localStorage.getItem(key), storageKey)).toBe("/performance");
  await page.goto("/");
  await expect(page).toHaveURL(/\/performance$/);
});

test("invalid remembered paths fall back to overview; explicit root query is honored",async({page})=>{
  await seedPortfolio(page);
  await page.goto("/");
  await expect(page.getByRole("heading",{name:"总览",exact:true})).toBeVisible();
  await page.evaluate(key=>localStorage.setItem(key,"//example.com"),storageKey);
  await page.reload();
  await expect(page.getByRole("heading",{name:"总览",exact:true})).toBeVisible();
  await page.evaluate(key=>localStorage.setItem(key,"/holdings"),storageKey);
  await page.goto("/?explicit=1");
  await expect(page.getByRole("heading",{name:"总览",exact:true})).toBeVisible();
  await expect(page).toHaveURL(/\/\?explicit=1$/);
});