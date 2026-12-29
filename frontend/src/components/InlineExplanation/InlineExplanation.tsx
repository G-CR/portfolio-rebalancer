import { Info } from "lucide-react";
import { useId, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import styles from "./InlineExplanation.module.css";

/** Optional help. Required instructions and warnings stay visible in the page. */
export function InlineExplanation({ label, children }: { label: string; children: ReactNode }) {
  const id = useId();
  const trigger = useRef<HTMLButtonElement>(null);
  const panel = useRef<HTMLDivElement>(null);
  const closeTimer = useRef<number | undefined>(undefined);
  const pointerType = useRef<string | null>(null);
  const keyboardFocused = useRef(false);
  const touchOpen = useRef(false);
  const [open, setOpen] = useState(false);

  const cancelClose = () => window.clearTimeout(closeTimer.current);
  const close = () => {
    cancelClose();
    touchOpen.current = false;
    keyboardFocused.current = false;
    setOpen(false);
  };
  const leave = () => {
    cancelClose();
    if (!keyboardFocused.current && !touchOpen.current) {
      // A small grace period allows moving onto the tooltip to read or scroll.
      closeTimer.current = window.setTimeout(() => setOpen(false), 110);
    }
  };

  useLayoutEffect(() => () => window.clearTimeout(closeTimer.current), []);

  useLayoutEffect(() => {
    if (!open || !trigger.current || !panel.current) return;
    const button = trigger.current;
    const tooltip = panel.current;
    // Native top layer avoids clipping in cards and scrollable work drawers.
    // On older browsers, fixed positioning remains the fallback.
    if (typeof tooltip.showPopover === "function") tooltip.showPopover();

    const place = () => {
      const anchor = button.getBoundingClientRect();
      const viewport = window.visualViewport;
      const vw = viewport?.width ?? document.documentElement.clientWidth;
      const vh = viewport?.height ?? document.documentElement.clientHeight;
      const vx = viewport?.offsetLeft ?? 0;
      const vy = viewport?.offsetTop ?? 0;
      const edge = 10;
      const gap = 6;
      if (anchor.bottom < vy || anchor.top > vy + vh) {
        close();
        return;
      }
      const width = Math.min(400, Math.max(0, vw - 2 * edge));
      tooltip.style.width = width + "px";
      tooltip.style.maxHeight = Math.max(0, vh - 2 * edge) + "px";
      const measured = tooltip.getBoundingClientRect().height;
      const above = Math.max(0, anchor.top - vy - edge - gap);
      const below = Math.max(0, vy + vh - anchor.bottom - edge - gap);
      const useAbove = below < measured && above > below;
      const room = useAbove ? above : below;
      tooltip.style.maxHeight = room + "px";
      const height = tooltip.getBoundingClientRect().height;
      const left = Math.max(vx + edge, Math.min(anchor.left + anchor.width / 2 - width / 2, vx + vw - width - edge));
      tooltip.style.left = left + "px";
      tooltip.style.top = (useAbove ? anchor.top - gap - height : anchor.bottom + gap) + "px";
    };

    const outside = (event: PointerEvent) => {
      const target = event.target as Node;
      if (!button.contains(target) && !tooltip.contains(target)) close();
    };
    const escape = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      event.preventDefault();
      // Within a work drawer, dismiss the help before Escape closes the drawer.
      event.stopPropagation();
      close();
    };
    place();
    window.addEventListener("resize", place);
    window.addEventListener("scroll", place, true);
    window.visualViewport?.addEventListener("resize", place);
    window.visualViewport?.addEventListener("scroll", place);
    document.addEventListener("pointerdown", outside, true);
    document.addEventListener("keydown", escape, true);
    return () => {
      if (typeof tooltip.hidePopover === "function" && tooltip.matches(":popover-open")) tooltip.hidePopover();
      window.removeEventListener("resize", place);
      window.removeEventListener("scroll", place, true);
      window.visualViewport?.removeEventListener("resize", place);
      window.visualViewport?.removeEventListener("scroll", place);
      document.removeEventListener("pointerdown", outside, true);
      document.removeEventListener("keydown", escape, true);
    };
  }, [open]);

  return (
    <div className={styles.help}>
      <span className={styles.label}>{label}</span>
      <button
        ref={trigger}
        className={styles.trigger}
        type="button"
        aria-label={label}
        aria-describedby={id}
        aria-expanded={open}
        onPointerEnter={event => {
          if (event.pointerType === "mouse") {
            cancelClose();
            setOpen(true);
          }
        }}
        onPointerLeave={event => {
          if (event.pointerType === "mouse") leave();
        }}
        onPointerDown={event => { pointerType.current = event.pointerType; }}
        onFocus={event => {
          if (event.currentTarget.matches(":focus-visible") && pointerType.current !== "touch") {
            cancelClose();
            keyboardFocused.current = true;
            setOpen(true);
          }
        }}
        onBlur={() => {
          keyboardFocused.current = false;
          pointerType.current = null;
          if (!touchOpen.current) close();
        }}
        onClick={event => {
          // Mouse uses hover only. Touch and assistive-technology activation toggle.
          if (event.detail === 0 || pointerType.current === "touch" || pointerType.current === "pen") {
            if (touchOpen.current || (event.detail === 0 && open)) close();
            else {
              cancelClose();
              touchOpen.current = true;
              setOpen(true);
            }
          }
        }}
      ><Info size={17} aria-hidden="true" /></button>
      <div
        ref={panel}
        id={id}
        className={styles.content}
        role="tooltip"
        popover="manual"
        hidden={!open}
        onPointerEnter={event => { if (event.pointerType === "mouse") cancelClose(); }}
        onPointerLeave={event => { if (event.pointerType === "mouse") leave(); }}
      >{children}</div>
    </div>
  );
}
