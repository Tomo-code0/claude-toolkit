/**
 * Apple Notes の読み書きの正本。notes-to-doc.mjs・notes-remove.mjs・collect.mjs が使う（Mac のみ）。
 *
 * Notes を操作する AppleScript は、osascript ではなく小さなアプレット（AssistantNotes.app）に走らせる。
 * アプレットは `open` で LaunchServices から起こすので、macOS の自動化の許可（TCC）を問われるのはアプレット自身になる。
 *   - osascript を node から起こすと、許可を問われるのは起こした側の連鎖（端末のアプリ、launchd のジョブの先頭、node など）で、
 *     起動の経路ごとに別の許可が要る。node は更新でパスと署名が変わるので、node に許可を取っても更新のたびに外れ、
 *     黙って時間切れになる（2026-11-29、定期実行の init で Notes を読めなかった）
 *   - アプレットは中身を変えない限り同じ署名のままなので、1台につき1回許可すれば、どの経路から呼んでも効く
 * アプレットはエンジンの外（APP_DIR）に、初めて使うときに osacompile で作る。AppleScript（APPLET）を変えると作り直し、
 * 許可も取り直しになるので、APPLET は引数をファイルで受ける汎用の形にして、めったに変えない。
 *
 * 結果の読み分け（Notes の応答を待ち切れずに終わった場合も、何が起きていたかを返す）：
 *   - 許可が無い（拒否された）：すぐに分かる。システム設定の「プライバシーとセキュリティ」→「オートメーション」で
 *     AssistantNotes に Notes を許す
 *   - 最初の軽い問い合わせに30秒答えが無い：許可を求める画面が出て応答を待っている可能性が高い（Notes の起動が遅いだけのこともある）
 *   - 時間切れで、許可は通っている：Notes が冷えている。冷えた最初の1回の検索は1分を超えることがある（2026-11-29 に87秒）。
 *     アプレットは打ち切られずに走り続けて Notes を温めるので、次の回は速い
 */
import { createHash } from 'crypto';
import { spawnSync } from 'child_process';
import { existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'fs';
import { tmpdir } from 'os';
import { join } from 'path';
import { HOME } from './instance.mjs';

const APP_DIR = join(HOME, 'Library', 'Application Support', 'assistant');
const APP = join(APP_DIR, 'AssistantNotes.app');
const STAMP = join(APP_DIR, 'AssistantNotes.sha256'); // 作ったときの APPLET の要約。違えば作り直す

// 要求は環境変数 ASSISTANT_NOTES_REQ のフォルダの op・title・body のファイルで受け、結果を result に書く。
// stage には、最初の軽い問い合わせの前に asking、通ったら allowed、30秒答えが無ければ waiting を書く（呼び手が時間切れのときに読む）
const APPLET = `
on readText(p)
  return read (POSIX file p) as «class utf8»
end readText
on writeText(p, t)
  set f to open for access (POSIX file p) with write permission
  set eof f to 0
  write t to f as «class utf8»
  close access f
end writeText
on run
  set req to system attribute "ASSISTANT_NOTES_REQ"
  set op to my readText(req & "/op")
  set noteTitle to my readText(req & "/title")
  set out to ""
  try
    my writeText(req & "/stage", "asking")
    try
      with timeout of 30 seconds
        tell application "Notes" to count accounts
      end timeout
      my writeText(req & "/stage", "allowed")
    on error errMsg number errNum
      if errNum is -1712 then
        my writeText(req & "/stage", "waiting")
      else
        error errMsg number errNum
      end if
    end try
    if op is "write" then set newBody to my readText(req & "/body")
    tell application "Notes"
      with timeout of 1800 seconds
        set matches to every note whose name is noteTitle
        if (count of matches) is 0 then
          set out to "NOTFOUND"
        else if op is "read" then
          set out to "OK" & linefeed & (body of item 1 of matches)
        else
          set body of item 1 of matches to newBody
          set out to "OK"
        end if
      end timeout
    end tell
  on error errMsg number errNum
    if errNum is -1743 then
      set out to "PERMISSION" & linefeed & errMsg
    else
      set out to "ERROR " & errNum & linefeed & errMsg
    end if
  end try
  my writeText(req & "/result", out)
end run
`;

const sha = (s) => createHash('sha256').update(s).digest('hex');
const run = (cmd, args) => {
  const r = spawnSync(cmd, args, { encoding: 'utf8' });
  if (r.status !== 0) throw new Error(`${cmd} ${args[0]} に失敗: ${(r.stderr || r.error?.message || '').trim()}`);
};

/** アプレットが無いか APPLET が変わっていれば作る。作ったら true（その端末で許可を一度求められる） */
export function ensureApplet() {
  const want = sha(APPLET);
  if (existsSync(APP) && existsSync(STAMP) && readFileSync(STAMP, 'utf8').trim() === want) return false;
  mkdirSync(APP_DIR, { recursive: true });
  const src = join(APP_DIR, 'AssistantNotes.applescript');
  writeFileSync(src, APPLET);
  rmSync(APP, { recursive: true, force: true });
  run('osacompile', ['-o', APP, src]);
  const plist = join(APP, 'Contents', 'Info.plist');
  // Dock に出さず、前に出さない。識別子は使い手を問わない固定の名前にする
  run('plutil', ['-replace', 'LSUIElement', '-bool', 'true', plist]);
  run('plutil', ['-replace', 'CFBundleIdentifier', '-string', 'local.assistant.notes', plist]);
  run('codesign', ['--force', '--sign', '-', APP]);
  writeFileSync(STAMP, `${want}\n`);
  return true;
}

function call(op, title, { body, timeoutSec = 120 } = {}) {
  if (process.platform !== 'darwin') throw new Error('Apple Notes は Mac でだけ読める');
  const built = ensureApplet();
  const req = mkdtempSync(join(tmpdir(), 'assistant-notes-'));
  try {
    writeFileSync(join(req, 'op'), op);
    writeFileSync(join(req, 'title'), title);
    if (body !== undefined) writeFileSync(join(req, 'body'), body);
    const r = spawnSync('open', ['-n', '-g', '-W', '--env', `ASSISTANT_NOTES_REQ=${req}`, '-a', APP], { encoding: 'utf8', timeout: timeoutSec * 1000 });
    const read = (name) => { try { return readFileSync(join(req, name), 'utf8'); } catch { return null; } };
    const result = read('result');
    const note = built ? `（${APP} を作った。この端末で Notes を操作する許可を一度求められる）` : '';
    if (result === null) {
      const stage = (read('stage') || '').trim();
      if (r.error?.code !== 'ETIMEDOUT') throw new Error(`AssistantNotes が結果を返さずに終わった（${(r.stderr || '').trim() || `終了コード ${r.status}`}）${note}`);
      if (stage === 'allowed') throw new Error(`Notes の応答を ${timeoutSec} 秒待ったが返らなかった。冷えた Notes の最初の検索は1分を超えることがあり、裏で続けて温めているので、次の回は速い${note}`);
      throw new Error(`Notes の許可を求める画面が応答を待っている可能性が高い（Notes の起動が遅いだけのこともある。${timeoutSec} 秒で打ち切った）。その端末の画面に許可を求める画面が出ていれば、AssistantNotes に Notes の操作を許す${note}`);
    }
    const [head, ...rest] = result.split('\n');
    if (head === 'OK') return rest.join('\n');
    if (head === 'NOTFOUND') return null;
    if (head === 'PERMISSION') throw new Error(`Notes を操作する許可が無い。システム設定 → プライバシーとセキュリティ → オートメーション で AssistantNotes に Notes を許す${note}`);
    throw new Error(`Notes の操作に失敗（${head}: ${rest.join(' ').trim().slice(0, 200)}）${note}`);
  } finally {
    rmSync(req, { recursive: true, force: true });
  }
}

/** 名前が title のノートの本文（HTML）。無ければ null。読めなければ理由つきで投げる */
export const readNote = (title, opts) => call('read', title, opts);

/** 名前が title のノートの本文を html に置き換える。ノートが無ければ false */
export const writeNote = (title, html, opts) => call('write', title, { ...opts, body: html }) !== null;
