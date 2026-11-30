/**
 * 控えの CSV を読み書きする小さな道具。インスタンスの data/closed.csv と predictions/accuracy.csv が使う。
 * 全フィールドを " で囲み、中の " は "" に、改行は空白に替える。ファイルの先頭に BOM を付ける（Excel・Numbers で化けないため）。
 */
import { readFileSync, writeFileSync, appendFileSync, existsSync, mkdirSync } from 'fs';
import { dirname } from 'path';

const quote = (v) => `"${String(v ?? '').replace(/\r?\n/g, ' ').replace(/"/g, '""')}"`;

/** 行（オブジェクトの並び）を columns の順で追記する。ファイルが無ければ BOM と見出しを先に書く */
export function appendRows(path, columns, rows) {
  if (!rows.length) return;
  mkdirSync(dirname(path), { recursive: true });
  if (!existsSync(path)) writeFileSync(path, `﻿${columns.map(quote).join(',')}\n`);
  appendFileSync(path, `${rows.map((r) => columns.map((c) => quote(r[c])).join(',')).join('\n')}\n`);
}

/** CSV を { 見出し: 値 } の並びに読む。無ければ空 */
export function readRows(path) {
  if (!existsSync(path)) return [];
  const text = readFileSync(path, 'utf8').replace(/^﻿/, '');
  const rows = [];
  let row = [], field = '', inQ = false;
  for (let i = 0; i < text.length; i++) {
    const c = text[i];
    if (inQ) {
      if (c === '"' && text[i + 1] === '"') { field += '"'; i++; } else if (c === '"') inQ = false; else field += c;
    } else if (c === '"') inQ = true;
    else if (c === ',') { row.push(field); field = ''; }
    else if (c === '\n' || c === '\r') {
      if (c === '\r' && text[i + 1] === '\n') i++;
      row.push(field); field = '';
      if (row.some((x) => x !== '')) rows.push(row);
      row = [];
    } else field += c;
  }
  if (field !== '' || row.length) { row.push(field); rows.push(row); }
  const [head, ...body] = rows;
  return (body || []).map((r) => Object.fromEntries(head.map((h, i) => [h, r[i] ?? ''])));
}
