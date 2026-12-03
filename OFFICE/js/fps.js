// fps.js — `?fps=1` shows a tiny frame-rate and per-frame-cost readout in the
// bottom-left corner. Off by default; does nothing when the flag is absent.
// "script" is main.js's own timing of the sky + update callbacks per frame
// (office.frameMs); "gap" is the real time between frames, which includes
// painting, so a big gap with a small script cost means the paint is the load.

export function init(office) {
  if (new URLSearchParams(location.search).get('fps') !== '1') return;
  const el = document.createElement('div');
  el.style.cssText = 'position:fixed;left:8px;bottom:8px;z-index:50;padding:3px 7px;border-radius:6px;' +
    'background:rgba(20,20,30,0.6);color:#d8ffe0;font:11px/1.3 ui-monospace,Consolas,monospace;' +
    'pointer-events:none;white-space:pre;font-variant-numeric:tabular-nums';
  el.textContent = 'fps …';
  document.body.appendChild(el);

  let frames = 0, since = performance.now(), prev = since, gapMax = 0, cost = 0, costMax = 0;
  const tick = (now) => {
    gapMax = Math.max(gapMax, now - prev);
    prev = now;
    frames++;
    const c = office.frameMs || 0;
    cost += c;
    costMax = Math.max(costMax, c);
    if (now - since >= 1000) {
      el.textContent = `${((frames * 1000) / (now - since)).toFixed(0)} fps   gap max ${gapMax.toFixed(0)} ms\nscript ${(cost / frames).toFixed(1)} ms avg  ${costMax.toFixed(1)} max`;
      frames = 0; cost = 0; costMax = 0; gapMax = 0; since = now;
    }
    requestAnimationFrame(tick);
  };
  requestAnimationFrame(tick);
}
