#!/usr/bin/env node
// 端末の環境の点検。読み取りだけで、設定の変更・インストール・削除・ネットワークへの接続をしない。
//
//   node envcheck.mjs --profile <組織の設定.json> [--month YYYY-MM] [--out <書き出す.json>]
//
// run.mjs が月に1回呼ぶ（README.md「4.2 端末の環境の点検」）。単独で動かすと標準出力に JSON を出す。
// 書き出すのは選択肢の値と、判定に使った手がかりの種類だけ。ファイルや会話の中身、認証情報、トークン、
// パス、MCP サーバーの名前は入れない。手がかりで確かに決められない項目は「未確認」にし、推測で埋めない。
//
// 値は組織の一覧（Google Sheets）の「Master」タブの選択肢に合わせる。判定の根拠は各関数の上に書く。
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

const UNKNOWN = "未確認";
const home = os.homedir();
const isWin = process.platform === "win32";
const exists = (p) => { try { fs.statSync(p); return true; } catch { return false; } };
const readJson = (p) => { try { return JSON.parse(fs.readFileSync(p, "utf8")); } catch { return null; } };
const CLAUDE_DIR = process.env.CLAUDE_CONFIG_DIR || path.join(home, ".claude");
// ~/.claude.json（Claude Code の利用者ごとの状態）。MCP サーバーと claude.ai のコネクタの記録を読む
const claudeJson = () => readJson(process.env.CLAUDE_CONFIG_DIR ? path.join(process.env.CLAUDE_CONFIG_DIR, ".claude.json") : path.join(home, ".claude.json"));

// PATH の上にそのコマンドがあるか（実行はしない）
function onPath(name) {
  const exts = isWin ? (process.env.PATHEXT || ".EXE;.CMD;.BAT").split(";").concat([""]) : [""];
  for (const dir of (process.env.PATH || "").split(path.delimiter)) {
    if (!dir) continue;
    for (const e of exts) { const p = path.join(dir, name + e.toLowerCase()); if (exists(p)) return p; const q = path.join(dir, name + e); if (exists(q)) return q; }
  }
  return null;
}

// OS：この端末の OS だけ。複数の端末を1行にまとめる（Mac・Windows）のは集める側
function osKind() {
  if (process.platform === "darwin") return { value: "Mac", basis: ["process.platform"] };
  if (isWin) return { value: "Windows", basis: ["process.platform"] };
  return { value: UNKNOWN, basis: ["process.platform が Mac・Windows でない"] };
}

// ClaudeCode導入
// 済：月次報告の設定（register.py が見つけた claude の場所）・PATH・~/.local/bin のどれかに claude の実体がある、
//     または VS Code の拡張（~/.vscode/extensions/anthropic.claude-code-*）がある
// 未：上のどれも無く、~/.claude も無い
// 未確認：実体は見つからないが ~/.claude はある（別の場所に入れた・消した後のどちらか決められない）
function claudeCode(conf) {
  const basis = [];
  if (conf.claude && exists(conf.claude)) basis.push("月次報告の設定にある claude の場所");
  if (onPath("claude")) basis.push("PATH の claude");
  if (exists(path.join(home, ".local", "bin", isWin ? "claude.exe" : "claude"))) basis.push("~/.local/bin の claude");
  try {
    if (fs.readdirSync(path.join(home, ".vscode", "extensions")).some((n) => n.startsWith("anthropic.claude-code"))) basis.push("VS Code の拡張 anthropic.claude-code");
  } catch {}
  if (basis.length) return { value: "済", basis };
  if (!exists(CLAUDE_DIR)) return { value: "未", basis: ["claude の実体も ~/.claude も無い"] };
  return { value: UNKNOWN, basis: ["~/.claude はあるが claude の実体が見つからない"] };
}

// 主な入口：セッションの記録（~/.claude/projects の jsonl）の各行の entrypoint を、その月の人の依頼の数で数える。
// cli（端末・Orca の中の Claude Code）と claude-vscode（VS Code の拡張）の多いほう。数え方は claude-usage と同じ欄。
// どちらも無く sdk-cli（claude -p の自動実行）などだけなら「Claude Code（種別未確認）」、記録が無ければ「未確認」。
// Cowork と claude.ai の画面は端末の記録に残らないので出さない
function entry(month) {
  if (!/^\d{4}-\d{2}$/.test(month || "")) return { value: UNKNOWN, basis: ["月の指定が無い"] };
  const [y, m] = month.split("-").map(Number);
  const from = new Date(y, m - 1, 1).getTime(), to = new Date(y, m, 1).getTime();
  const count = {};
  const walk = (dir) => {
    let ents = [];
    try { ents = fs.readdirSync(dir, { withFileTypes: true }); } catch { return; }
    for (const e of ents) {
      const p = path.join(dir, e.name);
      if (e.isDirectory()) { if (e.name !== "subagents") walk(p); continue; }
      if (!e.name.endsWith(".jsonl")) continue;
      try { if (fs.statSync(p).mtimeMs < from) continue; } catch { continue; }
      let text = "";
      try { text = fs.readFileSync(p, "utf8"); } catch { continue; }
      for (const line of text.split("\n")) {
        if (!line.includes('"entrypoint"') || !line.includes('"type":"user"')) continue;
        let r; try { r = JSON.parse(line); } catch { continue; }
        if (r.type !== "user" || r.isSidechain || r.isMeta || !r.entrypoint) continue;
        const t = Date.parse(r.timestamp);
        if (!(t >= from && t < to)) continue;
        count[r.entrypoint] = (count[r.entrypoint] || 0) + 1;
      }
    }
  };
  walk(path.join(CLAUDE_DIR, "projects"));
  const cli = count["cli"] || 0, vs = count["claude-vscode"] || 0;
  const total = Object.values(count).reduce((a, b) => a + b, 0);
  const basis = [`${month} のセッションの記録の entrypoint（cli ${cli}・claude-vscode ${vs}・その他 ${total - cli - vs}）`];
  if (cli || vs) return { value: cli >= vs ? "Claude Code（CLI）" : "Claude Code（VS Code）", basis };
  if (total) return { value: "Claude Code（種別未確認）", basis };
  return { value: UNKNOWN, basis: [`${month} のセッションの記録が無い`] };
}

// 配布リポジトリ（crpc-tools など）の導入
// 済：~/.claude/.wired-by（claude-toolkit の install.py が書く配線元の記録）の label が profile.installLabel と同じ
// 未：.wired-by が無い（配布物のインストーラが claude-toolkit を配置していない）
// 未確認：profile に installLabel が無い、または別の配線元が記録されている（後から別の入れ方で上書きされた）
function distribution(profile) {
  if (!profile.installLabel) return { value: UNKNOWN, basis: ["組織の設定に installLabel が無い"] };
  const marker = readJson(path.join(CLAUDE_DIR, ".wired-by"));
  if (!marker) return { value: exists(path.join(CLAUDE_DIR, ".wired-by")) ? UNKNOWN : "未", basis: ["~/.claude/.wired-by"] };
  if (marker.label === profile.installLabel) return { value: "済", basis: ["~/.claude/.wired-by の label"] };
  return { value: UNKNOWN, basis: ["~/.claude/.wired-by の label が別の配線元"] };
}

// Orca導入：Mac は /Applications か ~/Applications の Orca.app、Windows は %LOCALAPPDATA%\Programs\orca、どちらも PATH の orca。
// 済：どれかがある。未：Mac・Windows でどれも無い。それ以外の OS は未確認
function orca() {
  const basis = [];
  if (process.platform === "darwin") {
    if (exists("/Applications/Orca.app")) basis.push("/Applications/Orca.app");
    if (exists(path.join(home, "Applications", "Orca.app"))) basis.push("~/Applications/Orca.app");
  }
  if (isWin && process.env.LOCALAPPDATA && exists(path.join(process.env.LOCALAPPDATA, "Programs", "orca"))) basis.push("%LOCALAPPDATA%\\Programs\\orca");
  if (onPath("orca")) basis.push("PATH の orca");
  if (basis.length) return { value: "済", basis };
  if (process.platform === "darwin" || isWin) return { value: "未", basis: ["Orca.app・orca コマンドが無い"] };
  return { value: UNKNOWN, basis: ["Mac・Windows でない"] };
}

// Claude Code に登録した MCP サーバー（~/.claude.json の利用者の mcpServers と、プロジェクトごとの mcpServers）。
// 名前・コマンド・引数・URL をつないだ文字列の配列で返す（書き出しには入れない）
function mcpServers(cj) {
  const res = [];
  const add = (servers) => {
    for (const [name, s] of Object.entries(servers || {})) res.push([name, s && s.command, ...((s && s.args) || []), s && s.url].filter(Boolean).join(" "));
  };
  add(cj && cj.mcpServers);
  for (const p of Object.values((cj && cj.projects) || {})) add(p && p.mcpServers);
  return res;
}
// claude.ai のコネクタ（組織が claude.ai で用意するもの）を Claude Code で一度でも使った記録。
// ~/.claude.json の claudeAiMcpEverConnected に「claude.ai <コネクタ名>」が残る。今つながっているかは確かめない（ネットワークに出ない）
const everConnected = (cj) => (cj && Array.isArray(cj.claudeAiMcpEverConnected) ? cj.claudeAiMcpEverConnected : []);

// Google接続（Claude と Google の接続）
// 自前MCP：登録した MCP サーバーの名前・コマンド・引数に google・gmail・gdrive・calendar・sheets・workspace がある
// 組織コネクタ：claudeAiMcpEverConnected に claude.ai の Google 系（Gmail・Google Drive・Google Calendar など）がある
// 無：どちらも無い。両方あれば自前MCP を値にし、手がかりには両方を書く。~/.claude.json を読めなければ未確認
function google(cj) {
  if (!cj) return { value: UNKNOWN, basis: ["~/.claude.json を読めない"] };
  const basis = [];
  if (mcpServers(cj).some((s) => /google|gmail|gdrive|gcal|calendar|sheets|workspace/i.test(s))) basis.push("自前MCP：登録した MCP サーバー");
  if (everConnected(cj).some((n) => /^claude\.ai (Google|Gmail)/i.test(n))) basis.push("組織コネクタ：claudeAiMcpEverConnected");
  if (!basis.length) return { value: "無", basis: ["MCP サーバーにも claudeAiMcpEverConnected にも Google 系が無い"] };
  return { value: basis[0].startsWith("自前MCP") ? "自前MCP" : "組織コネクタ", basis };
}

// Box接続
// box（claude-toolkit）：~/.config/box/<アカウント>.json がある（tools/box のログインで作られる。中身は読まない）
// 旧Box CLI：PATH の box が npm の @box/cli を指す、または ~/.box（Box CLI の設定の置き場）がある
// 組織コネクタ：claudeAiMcpEverConnected に claude.ai Box がある
// 接続あり（経路未確認）：上のどれでもないが、登録した MCP サーバーの名前などに box がある
// 無：どれも無い。複数あれば上の順で先のものを値にし、手がかりにはすべて書く
function box(cj) {
  const basis = [];
  let accounts = [];
  try { accounts = fs.readdirSync(path.join(home, ".config", "box")).filter((n) => n.endsWith(".json") && !n.startsWith(".")); } catch {}
  if (accounts.length) basis.push(`box（claude-toolkit）：~/.config/box のアカウント ${accounts.length} 件`);
  let real = "";
  const p = onPath("box");
  try { if (p) real = fs.realpathSync(p); } catch {}
  let cliShim = false; // Windows の npm は box.cmd という小さな呼び出し口を置くので、中身に @box/cli があるかを見る
  if (p && isWin && /\.cmd$/i.test(p)) { try { cliShim = /@box[\\/]cli/i.test(fs.readFileSync(p, "utf8")); } catch {} }
  if (/@box[\\/]cli/i.test(real) || cliShim || exists(path.join(home, ".box"))) basis.push("旧Box CLI：@box/cli の box か ~/.box");
  if (everConnected(cj).some((n) => /^claude\.ai Box$/i.test(n))) basis.push("組織コネクタ：claudeAiMcpEverConnected");
  if (basis.length) return { value: basis[0].split("：")[0], basis };
  if (mcpServers(cj).some((s) => /\bbox\b/i.test(s))) return { value: "接続あり（経路未確認）", basis: ["登録した MCP サーバー"] };
  if (!cj) return { value: UNKNOWN, basis: ["~/.claude.json を読めない"] };
  return { value: "無", basis: ["~/.config/box・@box/cli・~/.box・claude.ai Box の記録が無い"] };
}

// 月次報告_直近提出月：この端末が自分の分を Box に置いた月（run.mjs の state.json の uploaded）の最も新しいもの。YYYY/MM
function lastSubmitted(uploaded) {
  const months = Object.keys(uploaded || {}).filter((m) => /^\d{4}-\d{2}$/.test(m)).sort();
  if (!months.length) return { value: null, basis: ["この端末から置いた報告が無い"] };
  return { value: months.at(-1).replace("-", "/"), basis: ["月次報告の記録（state.json の uploaded）"] };
}

// 点検の結果を作る。month は「主な入口」を数える月（run.mjs では報告を作る前月）
export function checkEnv({ profile, conf, host, month, uploaded }) {
  const cj = claudeJson();
  const items = {
    "OS": osKind(),
    "主な入口": entry(month),
    "ClaudeCode導入": claudeCode(conf),
    [`${profile.installLabel || "配布リポジトリ"}導入`]: distribution(profile),
    "Orca導入": orca(),
    "Google接続": google(cj),
    "Box接続": box(cj),
    "月次報告_直近提出月": lastSubmitted(uploaded),
  };
  return {
    schema: 1,
    org: profile.id,
    name: conf.name,
    host,
    checkedAt: new Date().toISOString(),
    entryMonth: month,
    values: Object.fromEntries(Object.entries(items).map(([k, v]) => [k, v.value])),
    basis: Object.fromEntries(Object.entries(items).map(([k, v]) => [k, v.basis])),
  };
}

// 単独で動かすとき
if (process.argv[1] && path.resolve(process.argv[1]) === path.resolve(new URL(import.meta.url).pathname.replace(/^\/([A-Za-z]:)/, "$1"))) {
  const args = process.argv.slice(2);
  const opt = (k) => { const i = args.indexOf(k); return i >= 0 ? args[i + 1] : undefined; };
  const profile = readJson(opt("--profile") || "");
  if (!profile || !profile.id) { console.error("使い方: node envcheck.mjs --profile <組織の設定.json> [--month YYYY-MM] [--out <file>]"); process.exit(1); }
  const confDir = process.env.MONTHLY_REPORT_HOME || path.join(home, ".config", profile.id);
  const conf = readJson(path.join(confDir, "monthly-report.json")) || {};
  const state = readJson(path.join(confDir, "monthly-report", "state.json")) || {};
  const now = new Date();
  const prev = new Date(now.getFullYear(), now.getMonth() - 1, 1);
  const month = opt("--month") || `${prev.getFullYear()}-${String(prev.getMonth() + 1).padStart(2, "0")}`;
  const host = (process.env.MONTHLY_REPORT_HOST || os.hostname()).replace(/\.local$/i, "").replace(/[^A-Za-z0-9-]+/g, "-").slice(0, 40) || "pc";
  const r = checkEnv({ profile, conf, host, month, uploaded: state.uploaded });
  const text = JSON.stringify(r, null, 2) + "\n";
  if (opt("--out")) fs.writeFileSync(opt("--out"), text, "utf8"); else process.stdout.write(text);
}
