/** Live meeting recorder: captures microphone (left channel) and computer audio (right channel).
 *
 *  Writing each source to its own stereo channel keeps the user ("Вы") and remote
 *  participants ("Собеседник") physically separated even during overlapped speech.
 *  Flushes int16 PCM chunks to IndexedDB every ~5s for crash recovery. */

import { appendDraftChunk, clearDraft, encodePcm16Wav, initDraft } from "./recStore";

const TARGET_RATE = 16000;
const BUFFER_SIZE = 4096;
// 20 buffers * 4096 samples / 16000 Hz ~= 5.12 s per IndexedDB flush.
const FLUSH_EVERY_BUFFERS = 20;

export interface RecorderLevels {
  mic: number;
  system: number;
}

export interface AudioDeviceOption {
  id: string;
  label: string;
}

export async function listMicrophones(): Promise<AudioDeviceOption[]> {
  if (typeof navigator === "undefined" || !navigator.mediaDevices?.enumerateDevices) return [];
  try {
    const devices = await navigator.mediaDevices.enumerateDevices();
    return devices
      .filter((d) => d.kind === "audioinput" && d.deviceId && d.deviceId !== "default")
      .map((d, idx) => ({
        id: d.deviceId,
        label: d.label || `Микрофон ${idx + 1}`,
      }));
  } catch {
    return [];
  }
}

export interface MeetingRecorder {
  pause: () => void;
  resume: () => void;
  stop: () => { file: File; dualChannel: boolean };
  cancel: () => void;
}

function floatToInt16(samples: Float32Array): Int16Array {
  const out = new Int16Array(samples.length);
  for (let i = 0; i < samples.length; i++) {
    const s = Math.max(-1, Math.min(1, samples[i]));
    out[i] = s < 0 ? s * 0x8000 : s * 0x7fff;
  }
  return out;
}

function concatInt16(chunks: Int16Array[]): Int16Array {
  const total = chunks.reduce((sum, c) => sum + c.length, 0);
  const out = new Int16Array(total);
  let offset = 0;
  for (const chunk of chunks) {
    out.set(chunk, offset);
    offset += chunk.length;
  }
  return out;
}

function rms(samples: Float32Array): number {
  let sum = 0;
  for (let i = 0; i < samples.length; i++) sum += samples[i] * samples[i];
  return Math.min(1, Math.sqrt(sum / Math.max(1, samples.length)) * 4.5);
}

function defaultFilename(): string {
  const now = new Date();
  const pad = (n: number) => String(n).padStart(2, "0");
  return `Встреча ${pad(now.getDate())}.${pad(now.getMonth() + 1)} ${pad(now.getHours())}-${pad(now.getMinutes())}.wav`;
}

function humanizeMediaError(error: unknown, source: "mic" | "system"): Error {
  const name = error instanceof DOMException ? error.name : error instanceof Error ? error.name : "";
  const msg = error instanceof Error ? error.message : String(error);
  if (name === "NotAllowedError" || name === "PermissionDeniedError" || /permission|denied/i.test(msg)) {
    return new Error(
      source === "mic"
        ? "Нет доступа к микрофону. Разрешите доступ в Настройках macOS → Конфиденциальность и безопасность → Микрофон."
        : "Нет доступа к звуку компьютера. Разрешите «Запись экрана и системного аудио» в Настройках macOS и перезапустите приложение.",
    );
  }
  if (name === "NotFoundError" || name === "DevicesNotFoundError") {
    return new Error(
      source === "mic"
        ? "Микрофон не найден. Проверьте, подключена ли гарнитура или встроенный микрофон."
        : "Источник системного звука не найден.",
    );
  }
  if (name === "NotReadableError" || name === "TrackStartError") {
    return new Error(
      source === "mic"
        ? "Микрофон занят другим приложением или не отвечает."
        : "Не удалось перехватить звук компьютера.",
    );
  }
  return error instanceof Error ? error : new Error(msg);
}

export async function startMeetingRecorder({
  mic,
  system,
  micDeviceId,
  onLevels,
  onTrackEnded,
}: {
  mic: boolean;
  system: boolean;
  micDeviceId?: string;
  onLevels?: (levels: RecorderLevels) => void;
  onTrackEnded?: (source: "mic" | "system") => void;
}): Promise<MeetingRecorder> {
  if (!mic && !system) {
    throw new Error("Включите хотя бы один источник звука: микрофон или звук компьютера.");
  }

  let micStream: MediaStream | null = null;
  let sysStream: MediaStream | null = null;

  try {
    if (mic) {
      try {
        micStream = await navigator.mediaDevices.getUserMedia({
          audio: {
            ...(micDeviceId ? { deviceId: { exact: micDeviceId } } : {}),
            echoCancellation: true,
            noiseSuppression: true,
            autoGainControl: true,
          },
          video: false,
        });
      } catch (err) {
        throw humanizeMediaError(err, "mic");
      }
    }
    if (system) {
      try {
        sysStream = await navigator.mediaDevices.getDisplayMedia({ audio: true, video: true });
      } catch (err) {
        throw humanizeMediaError(err, "system");
      }
      // Drop video tracks immediately: we only ever record audio.
      for (const track of sysStream.getVideoTracks()) track.stop();
      if (sysStream.getAudioTracks().length === 0) {
        throw new Error("Системный звук не получен. В диалоге выбора включите передачу аудио.");
      }
    }
  } catch (error) {
    micStream?.getTracks().forEach((t) => t.stop());
    sysStream?.getTracks().forEach((t) => t.stop());
    throw error;
  }

  const ctx = new AudioContext({ sampleRate: TARGET_RATE });
  const micChunks: Int16Array[] = [];
  const sysChunks: Int16Array[] = [];
  let pendingLeft: Int16Array[] = [];
  let pendingRight: Int16Array[] = [];
  let flushIndex = 0;
  const dualChannel = Boolean(micStream && sysStream);
  let paused = false;
  let stopped = false;

  void initDraft({
    startedAt: new Date().toISOString(),
    sampleRate: ctx.sampleRate,
    dualChannel,
  }).catch(() => {});

  const flushPending = () => {
    if (pendingLeft.length === 0) return;
    const leftBatch = concatInt16(pendingLeft);
    const rightBatch = dualChannel ? concatInt16(pendingRight) : null;
    pendingLeft = [];
    pendingRight = [];
    const idx = flushIndex++;
    void appendDraftChunk(idx, leftBatch, rightBatch).catch(() => {});
  };

  for (const track of micStream?.getAudioTracks() ?? []) {
    track.onended = () => {
      if (!stopped) onTrackEnded?.("mic");
    };
  }
  for (const track of sysStream?.getAudioTracks() ?? []) {
    track.onended = () => {
      if (!stopped) onTrackEnded?.("system");
    };
  }

  const muteGain = ctx.createGain();
  muteGain.gain.value = 0;
  muteGain.connect(ctx.destination);

  const processor = ctx.createScriptProcessor(BUFFER_SIZE, 2, 2);
  const merger = ctx.createChannelMerger(2);

  // Force each source to mono before merging so stereo system audio (e.g. a
  // speaker panned to the right channel) is summed rather than dropping R.
  if (micStream) {
    const micSource = ctx.createMediaStreamSource(micStream);
    const micMono = ctx.createGain();
    micMono.channelCount = 1;
    micMono.channelCountMode = "explicit";
    micMono.channelInterpretation = "speakers";
    micSource.connect(micMono);
    micMono.connect(merger, 0, 0);
  }
  if (sysStream) {
    const sysSource = ctx.createMediaStreamSource(sysStream);
    const sysMono = ctx.createGain();
    sysMono.channelCount = 1;
    sysMono.channelCountMode = "explicit";
    sysMono.channelInterpretation = "speakers";
    sysSource.connect(sysMono);
    sysMono.connect(merger, 0, dualChannel ? 1 : 0);
  }

  merger.connect(processor);
  processor.connect(muteGain);

  processor.onaudioprocess = (event) => {
    if (paused || stopped) return;
    const f0 = event.inputBuffer.getChannelData(0);
    const i0 = floatToInt16(f0);
    micChunks.push(i0);
    pendingLeft.push(i0);

    let f1: Float32Array | null = null;
    if (dualChannel) {
      f1 = event.inputBuffer.getChannelData(1);
      const i1 = floatToInt16(f1);
      sysChunks.push(i1);
      pendingRight.push(i1);
    }

    if (pendingLeft.length >= FLUSH_EVERY_BUFFERS) {
      flushPending();
    }

    onLevels?.({
      mic: micStream ? rms(f0) : 0,
      system: sysStream ? rms(f1 ?? f0) : 0,
    });
  };

  const cleanup = () => {
    stopped = true;
    processor.disconnect();
    merger.disconnect();
    muteGain.disconnect();
    micStream?.getTracks().forEach((t) => {
      t.onended = null;
      t.stop();
    });
    sysStream?.getTracks().forEach((t) => {
      t.onended = null;
      t.stop();
    });
    void ctx.close().catch(() => {});
  };

  return {
    pause: () => {
      paused = true;
      flushPending();
      onLevels?.({ mic: 0, system: 0 });
    },
    resume: () => {
      paused = false;
    },
    stop: () => {
      flushPending();
      cleanup();
      const blob = encodePcm16Wav(micChunks, dualChannel ? sysChunks : null, ctx.sampleRate);
      // Do NOT clear IndexedDB here: App clears the draft only after /api/analyse
      // succeeds, so a sidecar failure or crash mid-transcription never loses audio.
      return {
        file: new File([blob], defaultFilename(), { type: "audio/wav" }),
        dualChannel,
      };
    },
    cancel: () => {
      cleanup();
      void clearDraft();
    },
  };
}
