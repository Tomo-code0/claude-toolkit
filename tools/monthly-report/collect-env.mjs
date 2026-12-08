#!/usr/bin/env node
// 各端末が置いた環境の点検（envcheck.mjs の JSON）を Box のフォルダから集め、組織の一覧（Google Sheets）へ書く。
// 1か所（Box のそのフォルダを読める人の端末）で動かす。メンバーの端末では動かさない。README.md「4.3」。
//
//   node collect-env.mjs --profile <組織の設定.json>                     書く値と今の値の差を出すだけ（書かない）
//   node collect-env.mjs --profile <組織の設定.json> --write             差のあるセルを書き、読み戻して確かめる
//   node collect-env.mjs --profile <組織の設定.json> --only 齋藤俊樹     その氏名の行だけを扱う（何度でも付けられる）
//   node collect-env.mjs --profile <組織の設定.json> --sheet-from <file> シートを読まずに、spreadsheets.values.get の応答を写したファイルで差を出す（試験用。--write と併用不可）
//
// profile に要るもの：envBoxFolder（点検の置き場）、boxAccount、envSheet：
//   { "spreadsheetId": "...", "tab": "メンバー", "nameColumn": "氏名",
//     "columns": ["OS", "主な入口", ...]（書く列の見出し。点検の JSON の values の名前と同じ）,
//     "credential": "<トークンのファイル名>" }
// Google の認証は claude-toolkit の assistant と同じ仕組みを使う：~/.config/gdrive-mcp/credentials.json（OAuth の
// クライアント、Desktop 型）と、skills/assistant/scripts/auth-google.mjs で spreadsheets の権限を付けて取ったトークン
// （同じフォルダの <credential>）。置き場は環境変数 GOOGLE_CREDENTIAL_DIR で変えられる。
//
// 書くのは columns の列だけ。値が null・「未確認」のときはシートの値を上書きしない。シートに無い氏名は書かずに知らせる。
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const args = process.argv.slice(2);
const has = (k) => args.includes(k);
const opt = (k) => { const i = args.indexOf(k); return i >= 0 ? args[i + 1] : undefined; };
const opts = (k) => args.flatMap((a, i) => (a === k && args[i + 1] ? [args[i + 1]] : []));
const readJson = (p) => JSON.parse(fs.readFileSync(p, "utf8"));

const profile = readJson(opt("--profile") || "");
const sheet = profile.envSheet;
if (!profile.envBoxFolder || !profile.boxAccount || !sheet || !sheet.spreadsheetId || !sheet.tab || !Array.isArray(sheet.columns)) {
  console.error("組織の設定に envBoxFolder・boxAccount・envSheet（spreadsheetId・tab・columns）が要ります（README.md「4.3」）");
  process.exit(1);
}
const only = new Set(opts("--only"));
const UNKNOWN = "未確認";

// ---- 1. Box から各端末の最新の点検を読む ----
// ファイル名は <氏名>_<端末名>_<YYYYMMDD-HHMM>.json（run.mjs の envCheck）。端末名は英数字とハイフンだけなので、
// 最後の2つの「_」で切る。氏名と端末名ごとに日時が最も新しいものだけを取り寄せる
function box(boxArgs) {
  const py = process.env.PYTHON || (process.platform === "win32" ? "python" : "python3");
  const r = spawnSync(py, [path.join(HERE, "..", "box", "box.py"), profile.boxAccount, ...boxArgs], { encoding: "utf8", maxBuffer: 64 * 1024 * 1024 });
  if (r.status !== 0) throw new Error(`box ${boxArgs[0]} に失敗：${(r.stderr || r.error || "").toString().trim().slice(0, 200)}`);
  return r.stdout;
}
function latestPerDevice() {
  const files = JSON.parse(box(["items", String(profile.envBoxFolder), "--fields", "type,id,name"])).filter((x) => x.type === "file");
  const latest = new Map();
  for (const f of files) {
    const m = f.name.match(/^(.+)_([A-Za-z0-9-]+)_(\d{8}-\d{4})\.json$/);
    if (!m) continue;
    const [, name, host, stamp] = m;
    if (only.size && !only.has(name)) continue;
    const k = `${name}\t${host}`;
    if (!latest.has(k) || latest.get(k).stamp < stamp) latest.set(k, { id: f.id, file: f.name, name, host, stamp });
  }
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "collect-env-"));
  try {
    return [...latest.values()].map((x) => {
      const out = path.join(dir, `${x.id}.json`);
      box(["download", x.id, out]);
      return { ...x, data: readJson(out) };
    });
  } finally { fs.rmSync(dir, { recursive: true, force: true }); }
}

// ---- 2. 氏名ごとに端末をまとめる ----
// OS：端末の OS を合わせる（Mac と Windows の両方なら「Mac・Windows」）
// 導入の列：どれかの端末で「済」なら済、すべて「未」なら未、それ以外は未確認
// 主な入口：「未確認」「Claude Code（種別未確認）」でない値のうち、最も新しく点検した端末のもの。無ければ種別未確認、それも無ければ未確認
// Google接続・Box接続：下の順位で最も上の値（どれかの端末にあれば経路あり）。すべて「無」なら無
// 月次報告_直近提出月：最も新しい月
const RANK = {
  "Google接続": ["自前MCP", "組織コネクタ", "接続あり（経路未確認）", "無"],
  "Box接続": ["box（claude-toolkit）", "旧Box CLI", "組織コネクタ", "接続あり（経路未確認）", "無"],
};
function mergeDevices(devs) {
  devs = [...devs].sort((a, b) => String(b.data.checkedAt).localeCompare(String(a.data.checkedAt)));
  const vals = (k) => devs.map((d) => (d.data.values || {})[k]).filter((v) => v !== undefined && v !== null);
  const out = {};
  for (const col of sheet.columns) {
    const v = vals(col);
    if (col === "OS") {
      const os = ["Mac", "Windows"].filter((x) => v.includes(x));
      out[col] = os.length ? os.join("・") : UNKNOWN;
    } else if (col.endsWith("導入")) {
      out[col] = v.includes("済") ? "済" : v.length && v.every((x) => x === "未") ? "未" : UNKNOWN;
    } else if (col === "主な入口") {
      out[col] = v.find((x) => x !== UNKNOWN && x !== "Claude Code（種別未確認）") || (v.includes("Claude Code（種別未確認）") ? "Claude Code（種別未確認）" : UNKNOWN);
    } else if (RANK[col]) {
      out[col] = RANK[col].find((x) => v.includes(x)) || UNKNOWN;
    } else if (col === "月次報告_直近提出月") {
      out[col] = v.filter((x) => /^\d{4}\/\d{2}$/.test(x)).sort().at(-1) || null;
    } else {
      out[col] = v[0] ?? null;
    }
  }
  return out;
}

// ---- 3. Google Sheets ----
const CRED_DIR = process.env.GOOGLE_CREDENTIAL_DIR || path.join(os.homedir(), ".config", "gdrive-mcp");
async function accessToken() {
  if (!sheet.credential) throw new Error("envSheet.credential（トークンのファイル名）がありません");
  const credPath = path.join(CRED_DIR, sheet.credential);
  if (!fs.existsSync(path.join(CRED_DIR, "credentials.json"))) throw new Error(`Google の OAuth のクライアント（${CRED_DIR} の credentials.json）がありません（README.md「4.3」）`);
  if (!fs.existsSync(credPath)) throw new Error(`Google のトークン（${sheet.credential}）がありません。node skills/assistant/scripts/auth-google.mjs ${sheet.credential} spreadsheets で取る（README.md「4.3」）`);
  const creds = readJson(credPath);
  if (creds.expiry_date && creds.expiry_date > Date.now() + 60_000) return creds.access_token;
  const { client_id, client_secret } = readJson(path.join(CRED_DIR, "credentials.json")).installed;
  const res = await fetch("https://oauth2.googleapis.com/token", {
    method: "POST", headers: { "Content-Type": "application/x-www-form-urlencoded" },
    body: new URLSearchParams({ client_id, client_secret, refresh_token: creds.refresh_token, grant_type: "refresh_token" }).toString(),
  });
  const data = await res.json();
  if (data.error) throw new Error(`Google のトークンを更新できません：${data.error_description || data.error}（auth-google.mjs で取り直す）`);
  creds.access_token = data.access_token;
  creds.expiry_date = Date.now() + data.expires_in * 1000;
  fs.writeFileSync(credPath, JSON.stringify(creds, null, 2), { mode: 0o600 });
  return creds.access_token;
}
const API = `https://sheets.googleapis.com/v4/spreadsheets/${sheet.spreadsheetId}`;
const q = (s) => `'${s.replace(/'/g, "''")}'`;
async function readTab(token) {
  const res = await fetch(`${API}/values/${encodeURIComponent(`${q(sheet.tab)}!A1:ZZ`)}`, { headers: { Authorization: `Bearer ${token}` } });
  const d = await res.json();
  if (!res.ok) throw new Error(`シートを読めません：${JSON.stringify(d).slice(0, 200)}`);
  return d.values || [];
}
const colA1 = (i) => { let s = ""; for (i++; i > 0; i = Math.floor((i - 1) / 26)) s = String.fromCharCode(65 + ((i - 1) % 26)) + s; return s; };

// 書く値と今の値の差。null・未確認は書かない。見出しが無い列は知らせて飛ばす
function plan(rows, merged) {
  const head = rows[0] || [];
  const nameIdx = head.indexOf(sheet.nameColumn || "氏名");
  if (nameIdx < 0) throw new Error(`見出しに ${sheet.nameColumn || "氏名"} がありません`);
  const changes = [], notes = [];
  for (const [name, vals] of Object.entries(merged)) {
    const r = rows.findIndex((row, i) => i > 0 && (row[nameIdx] || "").replace(/[ 　]/g, "") === name);
    if (r < 0) { notes.push(`${name}：シートに行が無い（書かない）`); continue; }
    for (const col of sheet.columns) {
      const c = head.indexOf(col);
      if (c < 0) { notes.push(`見出しに「${col}」が無い（書かない）`); continue; }
      const v = vals[col];
      const before = rows[r][c] ?? "";
      if (v === null || v === undefined || v === UNKNOWN) { if (before !== "" || v === UNKNOWN) notes.push(`${name}・${col}：${v === null ? "値なし" : UNKNOWN}なので書かない（今：${before || "空"}）`); continue; }
      changes.push({ name, col, cell: `${colA1(c)}${r + 1}`, before, after: v, same: before === v });
    }
  }
  return { changes, notes: [...new Set(notes)] };
}

async function main() {
  if (has("--write") && opt("--sheet-from")) throw new Error("--sheet-from は差を出すときだけ使えます");
  const devs = latestPerDevice();
  const byName = {};
  for (const d of devs) (byName[d.name] ||= []).push(d);
  const merged = Object.fromEntries(Object.entries(byName).map(([n, ds]) => [n, mergeDevices(ds)]));
  console.log(`読んだ点検：${devs.map((d) => d.file).join("、") || "無し"}`);
  const token = opt("--sheet-from") ? null : await accessToken();
  const rows = token ? await readTab(token) : (readJson(opt("--sheet-from")).values || []);
  const { changes, notes } = plan(rows, merged);
  for (const c of changes) console.log(`${c.cell} ${c.name}・${c.col}：${c.before || "空"} → ${c.after}${c.same ? "（同じ）" : ""}`);
  for (const n of notes) console.log(`※ ${n}`);
  const todo = changes.filter((c) => !c.same);
  if (!has("--write")) { console.log(`書いていません（差のあるセル ${todo.length} 件。書くときは --write）`); return; }
  if (!todo.length) { console.log("差が無いので書きません"); return; }
  const res = await fetch(`${API}/values:batchUpdate`, {
    method: "POST", headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
    body: JSON.stringify({ valueInputOption: "RAW", data: todo.map((c) => ({ range: `${q(sheet.tab)}!${c.cell}`, values: [[c.after]] })) }),
  });
  const d = await res.json();
  if (!res.ok) throw new Error(`シートに書けません：${JSON.stringify(d).slice(0, 300)}`);
  // 読み戻して確かめる
  const back = await readTab(token);
  const bad = todo.filter((c) => {
    const m = c.cell.match(/^([A-Z]+)(\d+)$/);
    const ci = [...m[1]].reduce((a, ch) => a * 26 + ch.charCodeAt(0) - 64, 0) - 1;
    return ((back[Number(m[2]) - 1] || [])[ci] ?? "") !== c.after;
  });
  console.log(`${todo.length} セルを書きました。読み戻し：${bad.length ? `${bad.length} 件が違う（${bad.map((c) => c.cell).join("・")}）` : "すべて一致"}`);
  if (bad.length) process.exit(1);
}

main().catch((e) => { console.error(`失敗：${e.message}`); process.exit(1); });
