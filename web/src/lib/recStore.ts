/** IndexedDB crash-recovery store for an in-progress meeting recording.
 *
 *  Chunks are flushed every few seconds as int16 PCM so an unexpected tab close,
 *  battery drain or crash never loses a long call. */

const DB_NAME = "protokol.recording";
const STORE = "chunks";
const META_KEY = "meta";

export interface DraftMeta {
  startedAt: string;
  sampleRate: number;
  dualChannel: boolean;
}

interface StoredChunk {
  left: Int16Array;
  right: Int16Array | null;
}

export interface RecoverableDraft {
  meta: DraftMeta;
  durationSec: number;
  buildFile: () => { file: File; dualChannel: boolean };
}

function openDb(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const req = indexedDB.open(DB_NAME, 1);
    req.onupgradeneeded = () => {
      if (!req.result.objectStoreNames.contains(STORE)) {
        req.result.createObjectStore(STORE);
      }
    };
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
}

function txDone(tx: IDBTransaction): Promise<void> {
  return new Promise((resolve, reject) => {
    tx.oncomplete = () => resolve();
    tx.onerror = () => reject(tx.error);
    tx.onabort = () => reject(tx.error);
  });
}

export async function initDraft(meta: DraftMeta): Promise<void> {
  const db = await openDb();
  try {
    const tx = db.transaction(STORE, "readwrite");
    const store = tx.objectStore(STORE);
    store.clear();
    store.put(meta, META_KEY);
    await txDone(tx);
  } finally {
    db.close();
  }
}

export async function appendDraftChunk(
  index: number,
  left: Int16Array,
  right: Int16Array | null,
): Promise<void> {
  const db = await openDb();
  try {
    const tx = db.transaction(STORE, "readwrite");
    tx.objectStore(STORE).put({ left, right } satisfies StoredChunk, index);
    await txDone(tx);
  } finally {
    db.close();
  }
}

export async function clearDraft(): Promise<void> {
  try {
    const db = await openDb();
    try {
      const tx = db.transaction(STORE, "readwrite");
      tx.objectStore(STORE).clear();
      await txDone(tx);
    } finally {
      db.close();
    }
  } catch {
    /* ignore storage errors when cleaning up */
  }
}

export function encodePcm16Wav(
  left: Int16Array[],
  right: Int16Array[] | null,
  sampleRate: number,
): Blob {
  const totalSamples = left.reduce((sum, chunk) => sum + chunk.length, 0);
  const channels = right ? 2 : 1;
  const dataBytes = totalSamples * channels * 2;
  const buffer = new ArrayBuffer(44 + dataBytes);
  const view = new DataView(buffer);

  const writeStr = (offset: number, value: string) => {
    for (let i = 0; i < value.length; i++) view.setUint8(offset + i, value.charCodeAt(i));
  };

  writeStr(0, "RIFF");
  view.setUint32(4, 36 + dataBytes, true);
  writeStr(8, "WAVE");
  writeStr(12, "fmt ");
  view.setUint32(16, 16, true);
  view.setUint16(20, 1, true);
  view.setUint16(22, channels, true);
  view.setUint32(24, sampleRate, true);
  view.setUint32(28, sampleRate * channels * 2, true);
  view.setUint16(32, channels * 2, true);
  view.setUint16(34, 16, true);
  writeStr(36, "data");
  view.setUint32(40, dataBytes, true);

  let offset = 44;
  for (let c = 0; c < left.length; c++) {
    const lChunk = left[c];
    const rChunk = right ? right[c] : null;
    for (let i = 0; i < lChunk.length; i++) {
      view.setInt16(offset, lChunk[i], true);
      offset += 2;
      if (rChunk) {
        view.setInt16(offset, rChunk[i] ?? 0, true);
        offset += 2;
      }
    }
  }
  return new Blob([buffer], { type: "audio/wav" });
}

export async function loadDraft(): Promise<RecoverableDraft | null> {
  try {
    const db = await openDb();
    try {
      const tx = db.transaction(STORE, "readonly");
      const store = tx.objectStore(STORE);
      const keys = await new Promise<IDBValidKey[]>((resolve, reject) => {
        const req = store.getAllKeys();
        req.onsuccess = () => resolve(req.result);
        req.onerror = () => reject(req.error);
      });
      if (!keys.includes(META_KEY)) return null;
      const meta = await new Promise<DraftMeta>((resolve, reject) => {
        const req = store.get(META_KEY);
        req.onsuccess = () => resolve(req.result as DraftMeta);
        req.onerror = () => reject(req.error);
      });
      const numericKeys = keys
        .filter((k): k is number => typeof k === "number")
        .sort((a, b) => a - b);
      if (numericKeys.length === 0) return null;

      const leftChunks: Int16Array[] = [];
      const rightChunks: Int16Array[] = [];
      let totalSamples = 0;
      for (const k of numericKeys) {
        const chunk = await new Promise<StoredChunk | undefined>((resolve, reject) => {
          const req = store.get(k);
          req.onsuccess = () => resolve(req.result as StoredChunk | undefined);
          req.onerror = () => reject(req.error);
        });
        if (!chunk?.left?.length) continue;
        leftChunks.push(chunk.left);
        if (meta.dualChannel && chunk.right) rightChunks.push(chunk.right);
        totalSamples += chunk.left.length;
      }
      if (totalSamples === 0) return null;

      const durationSec = Math.round(totalSamples / meta.sampleRate);
      return {
        meta,
        durationSec,
        buildFile: () => {
          const blob = encodePcm16Wav(
            leftChunks,
            meta.dualChannel && rightChunks.length === leftChunks.length ? rightChunks : null,
            meta.sampleRate,
          );
          const date = new Date(meta.startedAt);
          const pad = (n: number) => String(n).padStart(2, "0");
          const name = `Восстановленная встреча ${pad(date.getDate())}.${pad(date.getMonth() + 1)} ${pad(date.getHours())}-${pad(date.getMinutes())}.wav`;
          return {
            file: new File([blob], name, { type: "audio/wav" }),
            dualChannel: meta.dualChannel && rightChunks.length === leftChunks.length,
          };
        },
      };
    } finally {
      db.close();
    }
  } catch {
    return null;
  }
}
