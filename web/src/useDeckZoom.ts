import {useEffect, useLayoutEffect, useRef, useState, type RefObject} from 'react';

const MIN_ZOOM = 1;
const MAX_ZOOM = 6;
/** Where the zoom buttons stop. Pinching goes anywhere in between. */
const ZOOM_STEPS = [1, 1.5, 2, 3, 4, 6];

const clamp = (zoom: number) => Math.min(MAX_ZOOM, Math.max(MIN_ZOOM, zoom));

/** Trackpad pinches arrive as ctrl+wheel; this turns their deltaY into a zoom factor. */
const WHEEL_SENSITIVITY = 0.01;

// Safari's non-standard pinch events (Mac trackpads; iOS sends touches as well).
interface GestureEvent extends UIEvent {
  scale: number;
  clientX: number;
  clientY: number;
}

/**
 * Zoom for a scrolling deck view, driven by buttons and by pinching: two fingers on a touch
 * screen, a trackpad pinch (ctrl+wheel in Chrome, Edge and Firefox; gesture events in Safari).
 * Pinches over `gestureRef` zoom the decks instead of the whole page, and the point between the
 * fingers stays put. `getScroller` returns the element whose scroll position to keep anchored.
 */
export const useDeckZoom = (
  gestureRef: RefObject<HTMLElement | null>,
  getScroller: () => HTMLElement | null | undefined,
) => {
  const [zoom, setZoom] = useState(MIN_ZOOM);
  const current = useRef(MIN_ZOOM);
  const anchor = useRef<{el: HTMLElement; fx: number; fy: number; ox: number; oy: number} | null>(null);

  /** Zoom to `next`, keeping the content under (clientX, clientY), or the middle, where it is. */
  const zoomTo = (next: number, clientX?: number, clientY?: number) => {
    const target = clamp(next);
    const el = getScroller();
    if (!el || Math.abs(target - current.current) < 0.001) return;
    const rect = el.getBoundingClientRect();
    const ox = clientX === undefined ? el.clientWidth / 2 : clientX - rect.left;
    const oy = clientY === undefined ? el.clientHeight / 2 : clientY - rect.top;
    anchor.current = {
      el,
      ox,
      oy,
      fx: (el.scrollLeft + ox) / el.scrollWidth,
      fy: (el.scrollTop + oy) / el.scrollHeight,
    };
    current.current = target;
    setZoom(target);
  };

  useLayoutEffect(() => {
    const a = anchor.current;
    if (!a) return;
    anchor.current = null;
    a.el.scrollLeft = a.fx * a.el.scrollWidth - a.ox;
    a.el.scrollTop = a.fy * a.el.scrollHeight - a.oy;
  }, [zoom]);

  // The listeners are attached once; they call whatever zoomTo the latest render made.
  const zoomToLatest = useRef(zoomTo);
  useLayoutEffect(() => {
    zoomToLatest.current = zoomTo;
  });

  useEffect(() => {
    const el = gestureRef.current;
    if (!el) return;
    const zoomBy = (factor: number, x: number, y: number) => zoomToLatest.current(current.current * factor, x, y);

    const onWheel = (e: WheelEvent) => {
      if (!e.ctrlKey) return; // a plain scroll
      e.preventDefault();
      zoomBy(Math.exp(-e.deltaY * WHEEL_SENSITIVITY), e.clientX, e.clientY);
    };

    let lastDistance = 0;
    const distance = (t: TouchList) => Math.hypot(t[0].clientX - t[1].clientX, t[0].clientY - t[1].clientY);
    const onTouchStart = (e: TouchEvent) => {
      if (e.touches.length === 2) lastDistance = distance(e.touches);
    };
    const onTouchMove = (e: TouchEvent) => {
      if (e.touches.length !== 2 || !lastDistance) return;
      e.preventDefault();
      const d = distance(e.touches);
      zoomBy(
        d / lastDistance,
        (e.touches[0].clientX + e.touches[1].clientX) / 2,
        (e.touches[0].clientY + e.touches[1].clientY) / 2,
      );
      lastDistance = d;
    };
    const onTouchEnd = (e: TouchEvent) => {
      if (e.touches.length < 2) lastDistance = 0;
    };

    // iOS fires these alongside the touches above, so they only zoom when no touch pinch is
    // running (a Mac trackpad); either way, they stop Safari zooming the page.
    let lastScale = 1;
    const onGestureStart = (e: Event) => {
      e.preventDefault();
      lastScale = 1;
    };
    const onGestureChange = (e: Event) => {
      e.preventDefault();
      const g = e as GestureEvent;
      if (!lastDistance) zoomBy(g.scale / lastScale, g.clientX, g.clientY);
      lastScale = g.scale;
    };

    const active = {passive: false};
    el.addEventListener('wheel', onWheel, active);
    el.addEventListener('touchstart', onTouchStart, active);
    el.addEventListener('touchmove', onTouchMove, active);
    el.addEventListener('touchend', onTouchEnd);
    el.addEventListener('touchcancel', onTouchEnd);
    el.addEventListener('gesturestart', onGestureStart, active);
    el.addEventListener('gesturechange', onGestureChange, active);
    return () => {
      el.removeEventListener('wheel', onWheel);
      el.removeEventListener('touchstart', onTouchStart);
      el.removeEventListener('touchmove', onTouchMove);
      el.removeEventListener('touchend', onTouchEnd);
      el.removeEventListener('touchcancel', onTouchEnd);
      el.removeEventListener('gesturestart', onGestureStart);
      el.removeEventListener('gesturechange', onGestureChange);
    };
  }, [gestureRef]);

  return {
    zoom,
    zoomIn: () => zoomTo(ZOOM_STEPS.find(step => step > zoom + 0.01) ?? MAX_ZOOM),
    zoomOut: () => zoomTo([...ZOOM_STEPS].reverse().find(step => step < zoom - 0.01) ?? MIN_ZOOM),
    canZoomIn: zoom < MAX_ZOOM - 0.01,
    canZoomOut: zoom > MIN_ZOOM + 0.01,
  };
};
