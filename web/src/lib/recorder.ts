/** Live meeting recorder: captures microphone (left channel) and computer audio (right channel).
 *
 *  Writing each source to its own stereo channel keeps the user ("Вы") and remote
 *  participants ("Собеседник") physically separated even during overlapped speech.
 *  Flushes int16 PCM chunks to IndexedDB every ~5s for crash recovery. */

import { appendDraftChunk, clearDraft, encodePcm16Wav, initDraft } from "./recStore";

const TARGET_RATE = 16000;
const BUFFER_SIZE = 4096;
// 24 buffers * 4096 samples / 16000 Hz ~= 6.14 s per IndexedDB flush & live chunk.
const FLUSH_EVERY_BUFFERS = 24;

const WORKLET_CODE = `
class PcmCaptureProcessor extends AudioWorkletProcessor {
  constructor(options) {
    super();
    const opts = (options && options.processorOptions) || {};
    this.bufferSize = opts.bufferSize || 4096;
    this.dual = Boolean(opts.dualChannel);
    this.paused = false;
    this.stopped = false;
    this.pos = 0;
    this.buf0 = new Float32Array(this.bufferSize);
    this.buf1 = this.dual ? new Float32Array(this.bufferSize) : null;
    this.port.onmessage = (e) => {
      if (e.data === "pause") this.paused = true;
      else if (e.data === "resume") this.paused = false;
      else if (e.data === "stop") this.stopped = true;
    };
  }
  _toInt16(f32) {
    const out = new Int16Array(f32.length);
    let sum = 0;
    for (let i = 0; i < f32.length; i++) {
      const s = Math.max(-1, Math.min(1, f32[i]));
      sum += s * s;
      out[i] = s < 0 ? s * 0x8000 : s * 0x7fff;
    }
    return { out, rms: Math.min(1, Math.sqrt(sum / Math.max(1, f32.length)) * 4.5) };
  }
  process(inputs) {
    if (this.stopped) return false;
    if (this.paused || !inputs.length || !inputs[0].length) return true;
    const ch0 = inputs[0][0];
    const ch1 = this.dual ? (inputs[0][1] || ch0) : null;
    const n = ch0.length;
    for (let i = 0; i < n; i++) {
      this.buf0[this.pos] = ch0[i];
      if (this.buf1 && ch1) this.buf1[this.pos] = ch1[i];
      this.pos += 1;
      if (this.pos >= this.bufferSize) {
        const a = this._toInt16(this.buf0);
        const b = this.buf1 ? this._toInt16(this.buf1) : null;
        const transfers = [a.out.buffer];
        if (b) transfers.push(b.out.buffer);
        this.port.postMessage(
          { left: a.out, right: b ? b.out : null, micRms: a.rms, sysRms: b ? b.rms : a.rms },
          transfers
        );
        this.pos = 0;
      }
    }
    return true;
  }
}
registerProcessor("pcm-capture-processor", PcmCaptureProcessor);
`;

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
  onLiveChunk,
}: {
  mic: boolean;
  system: boolean;
  micDeviceId?: string;
  onLevels?: (levels: RecorderLevels) => void;
  onTrackEnded?: (source: "mic" | "system") => void;
  onLiveChunk?: (blob: Blob, dualChannel: boolean, timeSec: number) => void;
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

  let totalSamples = 0;
  const flushPending = () => {
    if (pendingLeft.length === 0) return;
    const chunkTimeSec = Math.floor(totalSamples / ctx.sampleRate);
    const leftBatch = concatInt16(pendingLeft);
    const rightBatch = dualChannel ? concatInt16(pendingRight) : null;
    totalSamples += leftBatch.length;
    pendingLeft = [];
    pendingRight = [];
    const idx = flushIndex++;
    void appendDraftChunk(idx, leftBatch, rightBatch).catch(() => {});
    if (onLiveChunk && leftBatch.length >= ctx.sampleRate) {
      const liveBlob = encodePcm16Wav([leftBatch], rightBatch ? [rightBatch] : null, ctx.sampleRate);
      onLiveChunk(liveBlob, dualChannel, chunkTimeSec);
    }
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

  const pushBuffers = (i0: Int16Array, i1: Int16Array | null, micLevel: number, sysLevel: number) => {
    if (paused || stopped) return;
    micChunks.push(i0);
    pendingLeft.push(i0);
    if (dualChannel && i1) {
      sysChunks.push(i1);
      pendingRight.push(i1);
    }
    if (pendingLeft.length >= FLUSH_EVERY_BUFFERS) {
      flushPending();
    }
    onLevels?.({
      mic: micStream ? micLevel : 0,
      system: sysStream ? sysLevel : 0,
    });
  };

  let captureNode: AudioNode;
  let workletNode: AudioWorkletNode | null = null;
  let workletUrl = "";

  if (typeof AudioWorkletNode !== "undefined" && ctx.audioWorklet) {
    workletUrl = URL.createObjectURL(new Blob([WORKLET_CODE], { type: "application/javascript" }));
    await ctx.audioWorklet.addModule(workletUrl);
    workletNode = new AudioWorkletNode(ctx, "pcm-capture-processor", {
      numberOfInputs: 1,
      numberOfOutputs: 1,
      channelCount: 2,
      channelCountMode: "explicit",
      processorOptions: { bufferSize: BUFFER_SIZE, dualChannel },
    });
    workletNode.port.onmessage = (event) => {
      const { left, right, micRms, sysRms } = event.data as {
        left: Int16Array;
        right: Int16Array | null;
        micRms: number;
        sysRms: number;
      };
      pushBuffers(left, right, micRms, sysRms);
    };
    captureNode = workletNode;
  } else {
    const processor = ctx.createScriptProcessor(BUFFER_SIZE, 2, 2);
    processor.onaudioprocess = (event) => {
      const f0 = event.inputBuffer.getChannelData(0);
      const f1 = dualChannel ? event.inputBuffer.getChannelData(1) : null;
      pushBuffers(
        floatToInt16(f0),
        f1 ? floatToInt16(f1) : null,
        rms(f0),
        rms(f1 ?? f0),
      );
    };
    captureNode = processor;
  }

  merger.connect(captureNode);
  captureNode.connect(muteGain);

  const cleanup = () => {
    stopped = true;
    workletNode?.port.postMessage("stop");
    if (workletUrl) URL.revokeObjectURL(workletUrl);
    captureNode.disconnect();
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
      workletNode?.port.postMessage("pause");
      flushPending();
      onLevels?.({ mic: 0, system: 0 });
    },
    resume: () => {
      paused = false;
      workletNode?.port.postMessage("resume");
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
