#!/usr/bin/env python3
"""orca-bot-avatar.py — この Mac の Orca bot のアイコンを PNG に替える（macOS）。

  python3 orca-bot-avatar.py <bot の名前> <PNG>   # 例: python3 orca-bot-avatar.py HOMER homer.png
  python3 orca-bot-avatar.py --list               # bot の名前と今のアイコンを並べる

bot の名前は bot.json の name（大文字小文字は問わない）か、~/.orca/bots/ の下のフォルダ名。
PNG は正方形・一辺 512〜2000px・2MB 以下（Orca の受け入れ条件）。

`orca bot` のコマンドにアイコンを替えるものは無いので、Orca の runtime の RPC
`bots.avatar.upload` を、Orca の CLI 自身の通信部品（out/cli/runtime の sendRequest）で呼ぶ。
Orca の画面で画像を選んだときと同じ処理で、bot.json の avatar が `upload:<ハッシュ>` になり、
画像は bot のフォルダの avatar.png に入る。Orca が動いていなければ何もしない。
内部の RPC なので、Orca の更新で名前や引数が変わると失敗する。そのときはエラーを読んで直す。
"""
import base64
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile

BOTS_ROOT = os.path.expanduser("~/.orca/bots")
USER_DATA = os.path.expanduser("~/Library/Application Support/orca")
APP_CANDIDATES = ["/Applications/Orca.app", os.path.expanduser("~/Applications/Orca.app")]

# Orca の CLI の部品を読み込み、標準入力の JSON（method・params）で RPC を1回呼ぶ。
NODE_SCRIPT = """
const fs = require('fs');
const R = process.env.ORCA_CLI_RUNTIME;
const {sendRequest} = require(R + '/connection/transport.js');
const {readMetadata} = require(R + '/profile/metadata.js');
const req = JSON.parse(fs.readFileSync(0, 'utf8'));
sendRequest(readMetadata(process.env.ORCA_USER_DATA), req.method, req.params, 30000)
  .then(r => { process.stdout.write(JSON.stringify(r)); })
  .catch(e => { process.stderr.write(String(e.code || '') + ' ' + e.message + '\\n'); process.exit(1); });
"""


def die(msg):
    print(f"orca-bot-avatar: {msg}", file=sys.stderr)
    sys.exit(1)


def find_app():
    cli = shutil.which("orca")
    if cli:
        real = os.path.realpath(cli)
        if ".app/" in real:
            return real[: real.index(".app/") + 4]
    for path in APP_CANDIDATES:
        if os.path.isdir(path):
            return path
    die("Orca.app が見つからない")


def load_bots():
    bots = []
    if not os.path.isdir(BOTS_ROOT):
        return bots
    for folder in sorted(os.listdir(BOTS_ROOT)):
        path = os.path.join(BOTS_ROOT, folder, "bot.json")
        if os.path.isfile(path):
            with open(path, encoding="utf-8") as f:
                bots.append((folder, json.load(f)))
    return bots


def find_bot(name):
    for folder, bot in load_bots():
        if name.lower() in (folder.lower(), str(bot.get("name", "")).lower()):
            return folder, bot
    die(f"bot「{name}」が {BOTS_ROOT} に無い（--list で一覧）")


def check_png(data):
    if data[:8] != b"\x89PNG\r\n\x1a\n" or data[12:16] != b"IHDR":
        die("PNG ではない")
    width, height = struct.unpack(">II", data[16:24])
    if width != height or not 512 <= width <= 2000:
        die(f"正方形・一辺 512〜2000px にする（いまは {width}x{height}）")
    if len(data) > 2 * 1024 * 1024:
        die(f"2MB 以下にする（いまは {len(data)} バイト）")


def call(method, params):
    app = find_app()
    env = dict(os.environ, ELECTRON_RUN_AS_NODE="1",
               ORCA_CLI_RUNTIME=f"{app}/Contents/Resources/app.asar.unpacked/out/cli/runtime",
               ORCA_USER_DATA=USER_DATA)
    env.pop("NODE_OPTIONS", None)
    with tempfile.TemporaryDirectory() as tmp:
        script = os.path.join(tmp, "rpc.js")
        with open(script, "w", encoding="utf-8") as f:
            f.write(NODE_SCRIPT)
        proc = subprocess.run([f"{app}/Contents/MacOS/Orca", script],
                              input=json.dumps({"method": method, "params": params}),
                              capture_output=True, text=True, env=env, timeout=60)
    if proc.returncode != 0:
        die(f"{method} が失敗した: {proc.stderr.strip()}")
    res = json.loads(proc.stdout)
    if not res.get("ok"):
        die(f"{method} が失敗した: {json.dumps(res.get('error'), ensure_ascii=False)}")
    return res["result"]


def main():
    args = sys.argv[1:]
    if args == ["--list"]:
        for folder, bot in load_bots():
            print(f"{bot.get('name', folder)}\t{bot.get('avatar')}\t{os.path.join(BOTS_ROOT, folder)}")
        return
    if len(args) != 2 or args[0].startswith("-"):
        print(__doc__.strip().split("\n\n")[1], file=sys.stderr)
        sys.exit(2)
    name, png_path = args
    with open(os.path.expanduser(png_path), "rb") as f:
        data = f.read()
    check_png(data)
    folder, bot = find_bot(name)
    result = call("bots.avatar.upload", {"botId": bot["id"], "png": base64.b64encode(data).decode()})
    avatar = result["bot"]["avatar"]
    with open(os.path.join(BOTS_ROOT, folder, "avatar.png"), "rb") as f:
        if f.read() != data:
            die("設定の後の avatar.png が渡した PNG と違う")
    print(f"{result['bot']['name']} のアイコンを設定した（{avatar}）")


if __name__ == "__main__":
    main()
