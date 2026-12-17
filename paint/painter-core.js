var DeskpetPaint = (() => {
  var __defProp = Object.defineProperty;
  var __getOwnPropDesc = Object.getOwnPropertyDescriptor;
  var __getOwnPropNames = Object.getOwnPropertyNames;
  var __hasOwnProp = Object.prototype.hasOwnProperty;
  var __export = (target, all) => {
    for (var name in all)
      __defProp(target, name, { get: all[name], enumerable: true });
  };
  var __copyProps = (to, from, except, desc) => {
    if (from && typeof from === "object" || typeof from === "function") {
      for (let key of __getOwnPropNames(from))
        if (!__hasOwnProp.call(to, key) && key !== except)
          __defProp(to, key, { get: () => from[key], enumerable: !(desc = __getOwnPropDesc(from, key)) || desc.enumerable });
    }
    return to;
  };
  var __toCommonJS = (mod) => __copyProps(__defProp({}, "__esModule", { value: true }), mod);

  // paint/adapter.js
  var adapter_exports = {};
  __export(adapter_exports, {
    begin: () => begin,
    sample: () => sample
  });

  // ../KantanPainter/packages/painter-core/src/brushEngine.ts
  function clamp01(n) {
    return Math.max(0, Math.min(1, n));
  }
  function parseHex(color) {
    const hex = color.replace("#", "");
    if (hex.length === 3) {
      return {
        r: parseInt(hex[0] + hex[0], 16),
        g: parseInt(hex[1] + hex[1], 16),
        b: parseInt(hex[2] + hex[2], 16)
      };
    }
    return {
      r: parseInt(hex.slice(0, 2), 16) || 0,
      g: parseInt(hex.slice(2, 4), 16) || 0,
      b: parseInt(hex.slice(4, 6), 16) || 0
    };
  }
  function isPixelTip(tip2) {
    return (tip2.shape ?? "circle") === "square";
  }
  function pixelSize(tip2) {
    return Math.max(1, Math.round(tip2.size));
  }
  var STAMP_CACHE_LIMIT = 48;
  var stampCache = /* @__PURE__ */ new Map();
  function stampKey(tip2) {
    return [
      (Math.round(tip2.size * 2) / 2).toFixed(1),
      (Math.round(tip2.opacity * 32) / 32).toFixed(3),
      tip2.hardness.toFixed(3),
      tip2.color,
      tip2.erase ? "e" : "b",
      tip2.paper ? "p" : "a",
      tip2.shape ?? "circle",
      tip2.maskMode ?? "none"
    ].join("|");
  }
  function getStamp(tip2) {
    const key = stampKey(tip2);
    const cached = stampCache.get(key);
    if (cached) {
      stampCache.delete(key);
      stampCache.set(key, cached);
      return cached;
    }
    const size = stampBaseSize(tip2);
    const pad = 2;
    const dim = Math.ceil(size) + pad * 2;
    const canvas2 = document.createElement("canvas");
    canvas2.width = dim;
    canvas2.height = dim;
    const ctx2 = canvas2.getContext("2d");
    if (!ctx2) {
      stampCache.set(key, canvas2);
      return canvas2;
    }
    const cx = dim / 2;
    const cy = dim / 2;
    const r = size / 2;
    const hard = clamp01(tip2.hardness);
    const inner = r * hard;
    const alpha = Math.round(clamp01(tip2.opacity) * 32) / 32;
    const eraseLike = tip2.erase && !tip2.paper || tip2.maskMode === "erase";
    if (eraseLike) {
      if (hard >= 0.999) {
        ctx2.fillStyle = `rgba(0,0,0,${alpha})`;
        ctx2.beginPath();
        ctx2.arc(cx, cy, r, 0, Math.PI * 2);
        ctx2.fill();
      } else {
        const g = ctx2.createRadialGradient(cx, cy, inner, cx, cy, r);
        g.addColorStop(0, `rgba(0,0,0,${alpha})`);
        g.addColorStop(1, "rgba(0,0,0,0)");
        ctx2.fillStyle = g;
        ctx2.beginPath();
        ctx2.arc(cx, cy, r, 0, Math.PI * 2);
        ctx2.fill();
      }
    } else {
      const { r: R, g: G, b: B } = tip2.erase && tip2.paper ? { r: 255, g: 255, b: 255 } : parseHex(tip2.color);
      if (hard >= 0.999) {
        ctx2.fillStyle = `rgba(${R},${G},${B},${alpha})`;
        ctx2.beginPath();
        ctx2.arc(cx, cy, r, 0, Math.PI * 2);
        ctx2.fill();
      } else {
        const g = ctx2.createRadialGradient(cx, cy, inner, cx, cy, r);
        g.addColorStop(0, `rgba(${R},${G},${B},${alpha})`);
        g.addColorStop(1, `rgba(${R},${G},${B},0)`);
        ctx2.fillStyle = g;
        ctx2.beginPath();
        ctx2.arc(cx, cy, r, 0, Math.PI * 2);
        ctx2.fill();
      }
    }
    stampCache.set(key, canvas2);
    if (stampCache.size > STAMP_CACHE_LIMIT) {
      const oldest = stampCache.keys().next().value;
      if (oldest !== void 0) stampCache.delete(oldest);
    }
    return canvas2;
  }
  function spacingFor(tip2) {
    const soft = 1 - clamp01(tip2.hardness);
    return Math.max(0.35, (0.18 - soft * 0.08) * tip2.size);
  }
  function stampBaseSize(tip2) {
    return Math.max(1, Math.round(tip2.size * 2) / 2);
  }
  function applyComposite(ctx2, tip2) {
    if (tip2.maskMode === "erase" || tip2.erase && !tip2.paper) {
      ctx2.globalCompositeOperation = "destination-out";
    } else {
      ctx2.globalCompositeOperation = "source-over";
    }
  }
  function fillStyleFor(tip2) {
    const alpha = clamp01(tip2.opacity);
    if (tip2.erase && !tip2.paper || tip2.maskMode === "erase") {
      return `rgba(0,0,0,${alpha})`;
    }
    if (tip2.erase && tip2.paper) {
      return `rgba(255,255,255,${alpha})`;
    }
    const { r, g, b } = parseHex(tip2.color);
    return `rgba(${r},${g},${b},${alpha})`;
  }
  function stampPixelRaw(ctx2, tip2, x, y) {
    const size = pixelSize(tip2);
    const cx = Math.floor(x);
    const cy = Math.floor(y);
    ctx2.fillStyle = fillStyleFor(tip2);
    ctx2.fillRect(cx - Math.floor(size / 2), cy - Math.floor(size / 2), size, size);
  }
  function stampSoftRaw(ctx2, tip2, x, y) {
    const stamp = getStamp(tip2);
    const half = stamp.width / 2;
    ctx2.drawImage(stamp, x - half, y - half);
  }
  function stampOnce(ctx2, tip2, x, y) {
    ctx2.save();
    ctx2.imageSmoothingEnabled = !isPixelTip(tip2);
    applyComposite(ctx2, tip2);
    if (isPixelTip(tip2)) stampPixelRaw(ctx2, tip2, x, y);
    else stampSoftRaw(ctx2, tip2, x, y);
    ctx2.restore();
  }
  function strokePixelSegment(ctx2, from, to, tip2) {
    const x1 = Math.floor(to.x);
    const y1 = Math.floor(to.y);
    ctx2.save();
    ctx2.imageSmoothingEnabled = false;
    applyComposite(ctx2, tip2);
    if (!from) {
      stampPixelRaw(ctx2, tip2, x1, y1);
      ctx2.restore();
      return 0;
    }
    let x0 = Math.floor(from.x);
    let y0 = Math.floor(from.y);
    const dx = Math.abs(x1 - x0);
    const dy = Math.abs(y1 - y0);
    const sx = x0 < x1 ? 1 : -1;
    const sy = y0 < y1 ? 1 : -1;
    let err = dx - dy;
    for (; ; ) {
      stampPixelRaw(ctx2, tip2, x0, y0);
      if (x0 === x1 && y0 === y1) break;
      const e2 = 2 * err;
      if (e2 > -dy) {
        err -= dy;
        x0 += sx;
      }
      if (e2 < dx) {
        err += dx;
        y0 += sy;
      }
    }
    ctx2.restore();
    return 0;
  }
  function strokeSegment(ctx2, from, to, tip2, leftover) {
    if (isPixelTip(tip2)) {
      return strokePixelSegment(ctx2, from, to, tip2);
    }
    if (!from) {
      stampOnce(ctx2, tip2, to.x, to.y);
      return spacingFor(tip2);
    }
    const dx = to.x - from.x;
    const dy = to.y - from.y;
    const dist = Math.hypot(dx, dy);
    if (dist < 1e-3) return leftover;
    const spacing2 = spacingFor(tip2);
    const ux = dx / dist;
    const uy = dy / dist;
    let d = leftover;
    ctx2.save();
    ctx2.imageSmoothingEnabled = true;
    applyComposite(ctx2, tip2);
    while (d <= dist) {
      stampSoftRaw(ctx2, tip2, from.x + ux * d, from.y + uy * d);
      d += spacing2;
    }
    ctx2.restore();
    return d - dist;
  }
  function strokeSegmentPressure(ctx2, from, to, leftover, fromPressure, toPressure, tipAt) {
    const tipEnd = tipAt(toPressure);
    if (isPixelTip(tipEnd)) {
      return strokePixelSegment(ctx2, from, to, tipEnd);
    }
    if (!from) {
      stampOnce(ctx2, tipEnd, to.x, to.y);
      return spacingFor(tipEnd);
    }
    const dx = to.x - from.x;
    const dy = to.y - from.y;
    const dist = Math.hypot(dx, dy);
    if (dist < 1e-3) return leftover;
    const ux = dx / dist;
    const uy = dy / dist;
    let d = leftover;
    ctx2.save();
    applyComposite(ctx2, tipEnd);
    while (d <= dist) {
      const t = dist > 0 ? d / dist : 1;
      const p = fromPressure + (toPressure - fromPressure) * t;
      const tip2 = tipAt(p);
      stampSoftRaw(ctx2, tip2, from.x + ux * d, from.y + uy * d);
      d += spacingFor(tip2);
    }
    ctx2.restore();
    return d - dist;
  }

  // ../KantanPainter/packages/painter-core/src/floodFill.ts
  function clampFillRegion(region, width, height) {
    const x = Math.max(0, Math.floor(region?.x ?? 0));
    const y = Math.max(0, Math.floor(region?.y ?? 0));
    const right = Math.min(width, Math.ceil((region?.x ?? 0) + (region?.width ?? width)));
    const bottom = Math.min(height, Math.ceil((region?.y ?? 0) + (region?.height ?? height)));
    return { x, y, width: Math.max(0, right - x), height: Math.max(0, bottom - y) };
  }
  function extendFillRegion(region, x, y) {
    if (!region) return { x, y, width: 1, height: 1 };
    const left = Math.min(region.x, x);
    const top = Math.min(region.y, y);
    const right = Math.max(region.x + region.width - 1, x);
    const bottom = Math.max(region.y + region.height - 1, y);
    return { x: left, y: top, width: right - left + 1, height: bottom - top + 1 };
  }
  function idx(x, y, width) {
    return y * width + x;
  }
  function colorDist(data, i, r, g, b, a) {
    const o = i * 4;
    return Math.max(
      Math.abs(data[o] - r),
      Math.abs(data[o + 1] - g),
      Math.abs(data[o + 2] - b),
      Math.abs(data[o + 3] - a)
    );
  }
  function floodFillContiguous(dest, seedX, seedY, fillR, fillG, fillB, fillA, threshold, extraBarrier, region) {
    const { width, height, data } = dest;
    const bounds = clampFillRegion(region, width, height);
    const sx = Math.round(seedX);
    const sy = Math.round(seedY);
    if (sx < bounds.x || sy < bounds.y || sx >= bounds.x + bounds.width || sy >= bounds.y + bounds.height) return { painted: 0, region: null };
    const start = idx(sx, sy, width);
    if (extraBarrier?.[start]) return { painted: 0, region: null };
    const tr = data[start * 4];
    const tg = data[start * 4 + 1];
    const tb = data[start * 4 + 2];
    const ta = data[start * 4 + 3];
    const tol = Math.max(0, Math.min(255, Math.round(threshold)));
    if (colorDist(data, start, fillR, fillG, fillB, fillA) === 0 && tr === fillR && tg === fillG && tb === fillB && ta === fillA) {
      return { painted: 0, region: null };
    }
    const seen = new Uint8Array(width * height);
    const stack = [start];
    seen[start] = 1;
    let painted = 0;
    let paintedRegion = null;
    while (stack.length) {
      const i = stack.pop();
      if (extraBarrier?.[i]) continue;
      if (colorDist(data, i, tr, tg, tb, ta) > tol) continue;
      const o = i * 4;
      data[o] = fillR;
      data[o + 1] = fillG;
      data[o + 2] = fillB;
      data[o + 3] = fillA;
      painted++;
      paintedRegion = extendFillRegion(paintedRegion, i % width, i / width | 0);
      const x = i % width;
      const y = i / width | 0;
      const neighbors = [
        x > bounds.x ? i - 1 : -1,
        x < bounds.x + bounds.width - 1 ? i + 1 : -1,
        y > bounds.y ? i - width : -1,
        y < bounds.y + bounds.height - 1 ? i + width : -1
      ];
      for (const n of neighbors) {
        if (n < 0 || seen[n] || extraBarrier?.[n]) continue;
        seen[n] = 1;
        stack.push(n);
      }
    }
    return { painted, region: paintedRegion };
  }

  // ../KantanPainter/packages/painter-core/src/color.ts
  function rgbToHex(r, g, b) {
    const c = (n) => Math.max(0, Math.min(255, Math.round(n))).toString(16).padStart(2, "0");
    return `#${c(r)}${c(g)}${c(b)}`;
  }

  // ../KantanPainter/packages/painter-core/src/colorSample.ts
  function sampleHexAt(ctx2, x, y, width, height, opts) {
    const px = Math.max(0, Math.min(width - 1, Math.floor(x)));
    const py = Math.max(0, Math.min(height - 1, Math.floor(y)));
    const d = ctx2.getImageData(px, py, 1, 1).data;
    if (d[3] < 8) return opts?.emptyAsWhite ? "#ffffff" : null;
    return rgbToHex(d[0], d[1], d[2]);
  }

  // paint/adapter.js
  var canvas = document.createElement("canvas");
  var ctx = canvas.getContext("2d", { willReadFrequently: true });
  var previous = null;
  var spacing = 0;
  var tip;
  function upload(width, height, pixels) {
    canvas.width = width;
    canvas.height = height;
    const bytes = new Uint8ClampedArray(width * height * 4);
    if (Uint8Array.prototype.setFromBase64) {
      new Uint8Array(bytes.buffer).setFromBase64(pixels);
    } else {
      const raw = atob(pixels);
      for (let i = 0; i < raw.length; i++) bytes[i] = raw.charCodeAt(i);
    }
    ctx.putImageData(new ImageData(bytes, width, height), 0, 0);
  }
  function begin(width, height, pixels, settings) {
    if (pixels !== null) upload(width, height, pixels);
    tip = settings;
    previous = null;
    spacing = 0;
  }
  function patch(x, y, width, height) {
    if (width <= 0 || height <= 0) return "";
    const bytes = ctx.getImageData(x, y, width, height).data;
    if (Uint8Array.prototype.toBase64)
      return JSON.stringify([x, y, width, height, new Uint8Array(bytes.buffer).toBase64()]);
    let raw = "";
    for (let i = 0; i < bytes.length; i += 8192)
      raw += String.fromCharCode(...bytes.subarray(i, i + 8192));
    return JSON.stringify([x, y, width, height, btoa(raw)]);
  }
  function pressureTip(pressure) {
    return { ...tip, size: Math.max(1, tip.size * (0.25 + 0.75 * pressure)) };
  }
  function sample(tool, points) {
    const [x, y] = points[0];
    const { width, height } = canvas;
    if (tool === "Eyedropper") return sampleHexAt(ctx, x, y, width, height) || "";
    if (tool === "Fill") {
      const data = ctx.getImageData(0, 0, width, height);
      const rgb = parseInt(tip.color.slice(1), 16);
      const { region } = floodFillContiguous(
        data,
        Math.floor(x),
        Math.floor(y),
        rgb >> 16,
        rgb >> 8 & 255,
        rgb & 255,
        255,
        0
      );
      if (!region) return "";
      ctx.putImageData(data, 0, 0);
      return patch(region.x, region.y, region.width, region.height);
    }
    const start = previous || { x, y };
    let minX = start.x, maxX = start.x, minY = start.y, maxY = start.y;
    for (const [px, py, pressure = 1] of points) {
      const point = { x: px, y: py, pressure };
      const last = previous?.pressure ?? pressure;
      if (tool === "Pencil" || pressure === 1 && last === 1) {
        spacing = strokeSegment(ctx, previous, point, tip, spacing);
      } else {
        const grow = previous && previous.x === px && previous.y === py && pressure > last;
        spacing = strokeSegmentPressure(
          ctx,
          grow ? null : previous,
          point,
          spacing,
          last,
          pressure,
          pressureTip
        );
      }
      previous = point;
      minX = Math.min(minX, px);
      maxX = Math.max(maxX, px);
      minY = Math.min(minY, py);
      maxY = Math.max(maxY, py);
    }
    const pad = tip.size / 2 + 3;
    const left = Math.max(0, Math.floor(minX - pad));
    const top = Math.max(0, Math.floor(minY - pad));
    const right = Math.min(width, Math.ceil(maxX + pad));
    const bottom = Math.min(height, Math.ceil(maxY + pad));
    return patch(left, top, right - left, bottom - top);
  }
  return __toCommonJS(adapter_exports);
})();
