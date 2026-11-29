/**
 * 朝の一式（init）の後半の工程が、その日に最後まで通ったことの控え。インスタンスの data/steps.json に日付ごとに書く。
 *
 *   { "2026-11-29": { "log": "2026-11-29 03:21:05", "tasks": "…", "2w": "…", "init": "…" } }
 *
 * 書くのは、外へ書き込むスクリプト（doc-log.mjs・deadline-tasks.mjs・doc-2w.mjs）が --apply で最後まで通ったときと、
 * 無人の入口（headless.mjs）が当日の init の全工程を確かめたとき（init）。読むのは無人の入口。
 * 控えが無い工程はもう一度流してよい（各スクリプトは何度流しても同じ結果になる）。だから控えは「どこから再開するか」には使わず、
 * 「全部終わったか」の判定にだけ使う（docs/daily-and-update.md「7. 無人の入口」）。
 * 日付と時刻はその端末の時刻で書く。
 */
import { readFileSync, writeFileSync, mkdirSync, renameSync } from 'fs';
import { dirname } from 'path';
import { instance } from './instance.mjs';

const KEEP_DAYS = 14;
const pad = (n) => String(n).padStart(2, '0');
export const localYmd = (d = new Date()) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
const localStamp = (d) => `${localYmd(d)} ${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`;

const file = () => instance().file('data', 'steps.json');
function readAll() {
  try { return JSON.parse(readFileSync(file(), 'utf8')); } catch { return {}; }
}

/** 工程 name がいま最後まで通ったことを控える */
export function markStep(name, at = new Date()) {
  const all = readAll();
  const day = localYmd(at);
  all[day] = { ...(all[day] || {}), [name]: localStamp(at) };
  const kept = Object.fromEntries(Object.keys(all).sort().slice(-KEEP_DAYS).map((k) => [k, all[k]]));
  const path = file();
  mkdirSync(dirname(path), { recursive: true });
  // 途中で落ちても読めない JSON を残さないよう、別名に書いてから置き換える
  writeFileSync(`${path}.tmp`, `${JSON.stringify(kept, null, 1)}\n`);
  renameSync(`${path}.tmp`, path);
}

/** その日の控え { 工程: "YYYY-MM-DD HH:MM:SS" } */
export const stepsOn = (day = localYmd()) => readAll()[day] || {};
