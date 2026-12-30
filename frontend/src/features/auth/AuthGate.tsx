import { ChartPie, LockKeyhole, ShieldCheck } from "lucide-react";
import { createContext, useCallback, useContext, useEffect, useRef, useState, type FormEvent, type PropsWithChildren } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { apiRequest, ApiError, jsonBody } from "../../api/client";
import { ThemeControl } from "../theme/ThemeControl";
import styles from "./AuthGate.module.css";

type SessionStatus = { enabled: boolean; authenticated: boolean; expires_at?: number | null; public_origin?: string };
type AuthContextValue = { enabled: boolean; logout: () => Promise<void>; changePassword: () => void; busy: boolean };
const AuthContext = createContext<AuthContextValue>({ enabled: false, logout: async () => {}, changePassword: () => {}, busy: false });
export const useAuth = () => useContext(AuthContext);

function basicHeader(username: string, password: string) {
  const bytes = new TextEncoder().encode(username + ":" + password);
  return "Basic " + btoa(String.fromCharCode(...bytes));
}

function CredentialsForm({ status, stepUp, onSuccess, onCancel, onExpired, notice }: {
  status?: SessionStatus; stepUp: boolean; notice?: string;
  onSuccess: (status?: SessionStatus) => void; onCancel?: () => void; onExpired?: () => void;
}) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [remember, setRemember] = useState(false);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const insecure = import.meta.env.MODE !== "test" && window.location.protocol !== "https:" && !!status?.public_origin;

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (pending || !username.trim() || username.includes(":") || !password || insecure) return;
    setPending(true); setError("");
    try {
      const headers = { Authorization: basicHeader(username.trim(), password) };
      if (stepUp) {
        await apiRequest("/api/auth/reauthenticate", { method:"POST", headers });
        onSuccess();
      } else {
        const next = await apiRequest<SessionStatus>("/api/auth/login", {
          method:"POST", headers, body: jsonBody({ remember }),
        });
        if (!next.authenticated) throw new Error("Login was not confirmed.");
        onSuccess(next);
      }
    } catch (caught) {
      if(stepUp && caught instanceof ApiError && caught.status===401){onExpired?.();return;}
      setError(caught instanceof ApiError && caught.status===429
        ? "登录尝试过于频繁，请稍后重试。"
        : caught instanceof ApiError && (caught.status===401 || caught.status===403)
          ? "用户名或密码不正确，或登录已失效。"
          : "登录服务暂不可用，请稍后重试。");
    } finally {
      setPassword(""); setPending(false);
    }
  }

  return <main className={styles.root}>
    <div className={styles.brand}><ChartPie size={20} strokeWidth={1.8} aria-hidden="true"/>组合校准台</div>
    <section className={styles.card} aria-labelledby="auth-title">
      <span className={styles.mark}><LockKeyhole size={28} strokeWidth={1.8} aria-hidden="true"/></span>
      <p className={styles.eyebrow}>PRIVATE PORTFOLIO</p>
      <h1 id="auth-title">{stepUp?"验证身份":"欢迎回来"}</h1>
      <p className={styles.description}>{stepUp?"此敏感操作需要重新确认登录密码。验证成功后请重新执行操作。":"登录你的私人投资工作区，查看资产与配置。"}</p>
      {insecure ? <p role="alert" className={styles.error}>请使用 HTTPS 地址登录。<a href={status?.public_origin}>打开安全入口</a></p> : null}
      {notice && <p role="status" className={styles.success}>{notice}</p>}
      <form onSubmit={event=>void submit(event)} className={styles.form}>
        <label htmlFor="auth-username">用户名</label>
        <input id="auth-username" name="username" autoComplete="username" autoCapitalize="none" spellCheck={false} maxLength={256} required value={username} disabled={pending||insecure} onChange={event=>setUsername(event.target.value)} />
        <label htmlFor="auth-password">密码</label>
        <input id="auth-password" name="password" type="password" autoComplete="current-password" required value={password} disabled={pending||insecure} onChange={event=>setPassword(event.target.value)} />
        {!stepUp&&<label className={styles.remember}><input type="checkbox" checked={remember} disabled={pending||insecure} onChange={event=>setRemember(event.target.checked)}/>记住此设备 30 天</label>}
        {error&&<p className={styles.error} role="alert">{error}</p>}
        <button className={styles.primary} type="submit" disabled={pending||insecure||!username.trim()||!password}>{pending?"正在验证…":stepUp?"验证身份":"登录"}</button>
        {stepUp&&<button className={styles.linkButton} type="button" disabled={pending} onClick={onCancel}>取消，返回工作区</button>}
        {!stepUp&&<small className={styles.hint}>默认登录有效期 7 天。仅在自己的设备上勾选记住设备。</small>}
      </form>
    </section>
    <footer className={styles.footer}><ThemeControl /><ShieldCheck size={15} aria-hidden="true"/>私人资产空间 · 安全会话</footer>
  </main>;
}

function PasswordChangeForm({ status, onSuccess, onCancel, onExpired }: {
  status: SessionStatus; onSuccess: () => void; onCancel: () => void; onExpired: () => void;
}) {
  const [username,setUsername]=useState("");
  const [current,setCurrent]=useState("");
  const [next,setNext]=useState("");
  const [confirmation,setConfirmation]=useState("");
  const [pending,setPending]=useState(false);
  const [error,setError]=useState("");
  const insecure=import.meta.env.MODE!=="test" && window.location.protocol!=="https:" && !!status.public_origin;
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if(pending||insecure)return;
    if(next!==confirmation){setError("两次输入的新密码不一致。");return;}
    if(next===current){setError("新密码不能与当前密码相同。");return;}
    setPending(true);setError("");
    try{
      await apiRequest("/api/auth/password",{
        method:"POST",headers:{Authorization:basicHeader(username.trim(),current)},
        body:jsonBody({new_password:next,confirm_password:confirmation}),
      });
      onSuccess();
    }catch(caught){
      if(caught instanceof ApiError&&caught.status===401){onExpired();return;}
      setError(caught instanceof ApiError&&caught.status===429
        ?"尝试过于频繁，请稍后再试。"
        :caught instanceof ApiError&&caught.status===403?"用户名或当前密码不正确。"
        :caught instanceof ApiError&&caught.status===400?"请确认新密码符合要求。"
        :"修改未确认，请检查网络或重新登录。");
      setCurrent("");
    }finally{setPending(false);}
  }
  return <main className={styles.root}>
    <div className={styles.brand}><ChartPie size={20} strokeWidth={1.8} aria-hidden="true"/>组合校准台</div>
    <section className={styles.card} aria-labelledby="password-title">
      <span className={styles.mark}><LockKeyhole size={28} strokeWidth={1.8} aria-hidden="true"/></span>
      <p className={styles.eyebrow}>ACCOUNT SECURITY</p>
      <h1 id="password-title">修改密码</h1>
      <p className={styles.description}>验证当前密码后设置新密码。保存后所有设备将退出登录，请使用新密码重新登录。</p>
      {insecure&&<p role="alert" className={styles.error}>请使用 HTTPS 地址。<a href={status.public_origin}>打开安全入口</a></p>}
      <form onSubmit={event=>void submit(event)} className={styles.form}>
        <label htmlFor="password-username">用户名</label>
        <input id="password-username" name="username" autoComplete="username" autoCapitalize="none" spellCheck={false} maxLength={256} required value={username} disabled={pending||insecure} onChange={e=>setUsername(e.target.value)}/>
        <label htmlFor="password-current">当前密码</label>
        <input id="password-current" name="current-password" type="password" autoComplete="current-password" required value={current} disabled={pending||insecure} onChange={e=>setCurrent(e.target.value)}/>
        <label htmlFor="password-new">新密码</label>
        <input id="password-new" name="new-password" type="password" autoComplete="new-password" minLength={12} maxLength={128} required value={next} disabled={pending||insecure} onChange={e=>setNext(e.target.value)}/>
        <label htmlFor="password-confirm">确认新密码</label>
        <input id="password-confirm" name="confirm-password" type="password" autoComplete="new-password" minLength={12} maxLength={128} required value={confirmation} disabled={pending||insecure} onChange={e=>setConfirmation(e.target.value)}/>
        <small className={styles.hint}>使用 12–128 个字符，建议使用密码管理器生成。</small>
        {error&&<p role="alert" className={styles.error}>{error}</p>}
        <button className={styles.primary} type="submit" disabled={pending||insecure||!username.trim()||username.includes(":")||!current||!next||!confirmation}>{pending?"正在保存…":"保存新密码"}</button>
        <button className={styles.linkButton} type="button" disabled={pending} onClick={onCancel}>取消，返回工作台</button>
      </form>
    </section>
    <footer className={styles.footer}><ThemeControl /><ShieldCheck size={15} aria-hidden="true"/>私有资产空间 · 安全会话</footer>
  </main>;
}

export function AuthGate({ children }: PropsWithChildren) {
  const queryClient=useQueryClient();
  const [status,setStatus]=useState<SessionStatus>();
  const [error,setError]=useState(false);
  const [stepUp,setStepUp]=useState(false);
  const [changing,setChanging]=useState(false);
  const [loginNotice,setLoginNotice]=useState("");
  const [busy,setBusy]=useState(false);
  const [notice,setNotice]=useState("");
  const version=useRef(0);
  const refresh=useCallback(async()=>{
    const request=++version.current;
    try {
      const next=await apiRequest<SessionStatus>("/api/auth/session");
      if(request!==version.current)return;
      if(!next.authenticated){queryClient.clear();setChanging(false);setStepUp(false);}
      setStatus(next); setError(false);
    }catch{
      if(request!==version.current)return;
      queryClient.clear();
      setStatus(undefined);setError(true);
    }
  },[queryClient]);
  const expire=useCallback(()=>{
    version.current++;
    queryClient.clear();
    setStatus(current=>({ ...current,enabled:true,authenticated:false }));
    setStepUp(false);setChanging(false);setNotice("");setLoginNotice("");setError(false);
  },[queryClient]);

  useEffect(()=>{
    void refresh();
    const onFocus=()=>{if(document.visibilityState!=="hidden")void refresh();};
    const requireAuth=()=>expire();
    const requireRecent=()=>{setStepUp(true);setNotice("");};
    window.addEventListener("focus",onFocus);
    document.addEventListener("visibilitychange",onFocus);
    window.addEventListener("portfolio:auth-required",requireAuth);
    window.addEventListener("portfolio:reauth-required",requireRecent);
    const interval=window.setInterval(onFocus,60_000);
    return()=>{ version.current++; window.clearInterval(interval); window.removeEventListener("focus",onFocus);
      document.removeEventListener("visibilitychange",onFocus);
      window.removeEventListener("portfolio:auth-required",requireAuth);
      window.removeEventListener("portfolio:reauth-required",requireRecent); };
  },[refresh,expire]);
  useEffect(()=>{
    if(!status?.enabled||!status.authenticated||!status.expires_at)return;
    const delay=Math.max(0,status.expires_at*1000-Date.now());
    // Long durations exceed the browser timer limit; regular polling covers them.
    if(delay>2_147_483_647)return;
    const timer=window.setTimeout(expire,delay);
    return()=>window.clearTimeout(timer);
  },[status,expire]);

  const logout=useCallback(async()=>{
    if(busy)return;
    setBusy(true);setNotice("");
    try{
      await apiRequest("/api/auth/logout",{method:"POST"});
      expire();
    }catch{
      setNotice("退出登录失败，请重试。");
    }finally{setBusy(false);}
  },[busy,expire]);

  if(error)return <main className={styles.root}><section className={styles.card}><h1>无法连接登录服务</h1><p>数据未载入，请检查网络后重试。</p><button className={styles.primary} onClick={()=>void refresh()}>重新连接</button></section></main>;
  if(!status)return <main className={styles.root}><p role="status">正在验证登录状态…</p></main>;
  if(!status.authenticated)return <CredentialsForm status={status} notice={loginNotice} stepUp={false} onSuccess={next=>{if(next){version.current++;queryClient.clear();setStatus(next);setStepUp(false);setNotice("");setLoginNotice("");}}}/>;
  if(changing&&status.enabled)return <PasswordChangeForm status={status} onSuccess={()=>{expire();setLoginNotice("密码已修改，请使用新密码重新登录。");}} onCancel={()=>setChanging(false)} onExpired={expire}/>;
  if(stepUp&&status.enabled)return <CredentialsForm status={status} stepUp onSuccess={()=>{setStepUp(false);setNotice("身份已验证，请重新执行刚才的操作。");}} onCancel={()=>setStepUp(false)} onExpired={expire}/>;
  return <AuthContext.Provider value={{enabled:status.enabled,logout,busy,changePassword:()=>setChanging(true)}}>{children}
    {notice&&<div className={styles.notice} role="status">{notice}<button type="button" onClick={()=>setNotice("")}>关闭</button></div>}
  </AuthContext.Provider>;
}
