/**
 * Windows で fetch の直後に process.exit を呼ぶと、Node が
 * `Assertion failed: !(handle->flags & UV_HANDLE_CLOSING), file src\win\async.c` で落ち、終了コードが 127 になる。
 * 2026-12-06 に 311C4W991（Node v24.18.0）で確かめた。doc-log.mjs は「移すものは無かった」と書いた後、毎回 127 で終わっていた。
 * fetch を使わない https・DNS では落ちず、fetch の後に 100ms 待ってから process.exit すると10回とも落ちなかった（30ms では8回中2回落ちた）。
 * dispatcher を閉じても直らない。Node 側の不具合（nodejs/node#56645）で、直った版は確かめていない。
 *
 * エンジンのスクリプトは process.exit をあちこちで呼ぶので、呼び出しを書き換えず、Windows でだけ process.exit を包み、
 * 終わる前に WAIT_MS だけ同期で待つ。同期で待つので、process.exit の後ろの処理が走ることはなく、終了コードもそのまま。
 * 自然に終わる（process.exit を呼ばない）ときは包みを通らない。
 * fetch を使うスクリプトはすべて lib/instance.mjs を読むので、そこから読み込む。
 */
const WAIT_MS = 200;

if (process.platform === 'win32' && !process.exit.winExitWrapped) {
  const exit = process.exit.bind(process);
  const wrapped = (code) => {
    Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, WAIT_MS);
    return exit(code);
  };
  wrapped.winExitWrapped = true;
  process.exit = wrapped;
}
