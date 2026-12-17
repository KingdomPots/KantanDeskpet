// Deskpet adapter. Bundle with the sibling KantanPainter checkout (see README).
import {strokeSegment, strokeSegmentPressure} from '../../KantanPainter/packages/painter-core/src/brushEngine';
import {floodFillContiguous} from '../../KantanPainter/packages/painter-core/src/floodFill';
import {sampleHexAt} from '../../KantanPainter/packages/painter-core/src/colorSample';

const canvas = document.createElement('canvas');
const ctx = canvas.getContext('2d', {willReadFrequently: true});
let previous = null;
let spacing = 0;
let tip;

function upload(width, height, pixels) {
  canvas.width = width;
  canvas.height = height;
  // Avoid a JS callback for every channel of every pixel on pointer-down.
  const bytes = new Uint8ClampedArray(width * height * 4);
  if (Uint8Array.prototype.setFromBase64) {
    new Uint8Array(bytes.buffer).setFromBase64(pixels);
  } else {
    const raw = atob(pixels);
    for (let i = 0; i < raw.length; i++) bytes[i] = raw.charCodeAt(i);
  }
  ctx.putImageData(new ImageData(bytes, width, height), 0, 0);
}

export function begin(width, height, pixels, settings) {
  if (pixels !== null) upload(width, height, pixels);
  tip = settings;
  previous = null;
  spacing = 0;
}

function patch(x, y, width, height) {
  if (width <= 0 || height <= 0) return '';
  const bytes = ctx.getImageData(x, y, width, height).data;
  if (Uint8Array.prototype.toBase64)
    return JSON.stringify([x, y, width, height, new Uint8Array(bytes.buffer).toBase64()]);
  let raw = '';
  for (let i = 0; i < bytes.length; i += 8192)
    raw += String.fromCharCode(...bytes.subarray(i, i + 8192));
  return JSON.stringify([x, y, width, height, btoa(raw)]);
}

function pressureTip(pressure) {
  return {...tip, size: Math.max(1, tip.size * (0.25 + 0.75 * pressure))};
}

export function sample(tool, points) {
  const [x, y] = points[0];
  const {width, height} = canvas;
  if (tool === 'Eyedropper') return sampleHexAt(ctx, x, y, width, height) || '';
  if (tool === 'Fill') {
    const data = ctx.getImageData(0, 0, width, height);
    const rgb = parseInt(tip.color.slice(1), 16);
    const {region} = floodFillContiguous(data, Math.floor(x), Math.floor(y),
      rgb >> 16, rgb >> 8 & 255, rgb & 255, 255, 0);
    if (!region) return '';
    ctx.putImageData(data, 0, 0);
    return patch(region.x, region.y, region.width, region.height);
  }
  // Preserve every corner and the brush's residual spacing. Read pixels once
  // for the whole batch, including the segment from the preceding batch.
  const start = previous || {x, y};
  let minX = start.x, maxX = start.x, minY = start.y, maxY = start.y;
  for (const [px, py, pressure = 1] of points) {
    const point = {x: px, y: py, pressure};
    const last = previous?.pressure ?? pressure;
    if (tool === 'Pencil' || (pressure === 1 && last === 1)) {
      spacing = strokeSegment(ctx, previous, point, tip, spacing);
    } else {
      // A stationary tip can widen without travelling another dab spacing.
      const grow = previous && previous.x === px && previous.y === py && pressure > last;
      spacing = strokeSegmentPressure(ctx, grow ? null : previous, point, spacing,
                                      last, pressure, pressureTip);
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
  return patch(left, top, right-left, bottom-top);
}
