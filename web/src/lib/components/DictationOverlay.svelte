<script lang="ts">
  import { Mic, Square, X } from "lucide-svelte";
  import { onDestroy, onMount } from "svelte";
  import { dictateAudio, getSettings } from "../../api";

  type Phase = "idle" | "recording" | "transcribing" | "done" | "error";

  let phase: Phase = "idle";
  let seconds = 0;
  let statusText = "";
  let timer: ReturnType<typeof setInterval> | null = null;
  let silenceTimer: ReturnType<typeof setInterval> | null = null;
  let hideTimer: ReturnType<typeof setTimeout> | null = null;
  let recorder: MediaRecorder | null = null;
  let stream: MediaStream | null = null;
  let audioCtx: AudioContext | null = null;
  let chunks: Blob[] = [];
  let startedAtMs = 0;
  let unsubToggle: (() => void) | null = null;
  let unsubStart: (() => void) | null = null;
  let unsubStop: (() => void) | null = null;

  function clearTimers() {
    if (timer) {
      clearInterval(timer);
      timer = null;
    }
    if (silenceTimer) {
      clearInterval(silenceTimer);
      silenceTimer = null;
    }
    if (hideTimer) {
      clearTimeout(hideTimer);
      hideTimer = null;
    }
  }

  function releaseMic() {
    if (audioCtx) {
      void audioCtx.close().catch(() => {});
      audioCtx = null;
    }
    if (stream) {
      for (const track of stream.getTracks()) track.stop();
      stream = null;
    }
    recorder = null;
  }

  function scheduleHide(ms = 2200) {
    if (hideTimer) clearTimeout(hideTimer);
    hideTimer = setTimeout(() => {
      phase = "idle";
      statusText = "";
      window.protokolDesktop?.hideDictationOverlay?.();
    }, ms);
  }

  async function startRecording() {
    clearTimers();
    chunks = [];
    seconds = 0;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const mime = MediaRecorder.isTypeSupported("audio/webm;codecs=opus")
        ? "audio/webm;codecs=opus"
        : "audio/webm";
      const rec = new MediaRecorder(stream, { mimeType: mime });
      recorder = rec;
      rec.ondataavailable = (e) => {
        if (e.data && e.data.size > 0) chunks.push(e.data);
      };
      rec.onstop = () => {
        void finishRecording();
      };
      rec.start(200);
      startedAtMs = Date.now();
      phase = "recording";
      statusText = "Идёт диктовка…";
      window.protokolDesktop?.setDictationState?.(true);
      timer = setInterval(() => {
        seconds += 1;
      }, 1000);

      const cfg = await getSettings().catch(() => null);
      if (cfg?.dictation_mode === "silence" && stream) {
        try {
          audioCtx = new AudioContext();
          const source = audioCtx.createMediaStreamSource(stream);
          const analyser = audioCtx.createAnalyser();
          analyser.fftSize = 1024;
          source.connect(analyser);
          const buf = new Uint8Array(analyser.fftSize);
          let heardSpeech = false;
          let silentSince = 0;
          const startedAt = Date.now();
          silenceTimer = setInterval(() => {
            if (phase !== "recording") return;
            analyser.getByteTimeDomainData(buf);
            let sum = 0;
            for (let i = 0; i < buf.length; i += 1) {
              const v = (buf[i] - 128) / 128;
              sum += v * v;
            }
            const rms = Math.sqrt(sum / buf.length);
            if (rms > 0.025) {
              heardSpeech = true;
              silentSince = 0;
            } else if (heardSpeech || Date.now() - startedAt > 2500) {
              if (!silentSince) silentSince = Date.now();
              if (Date.now() - silentSince >= 1600) stopRecording();
            }
          }, 150);
        } catch {
          /* fallback to manual stop if AudioContext unavailable */
        }
      }
    } catch (e) {
      releaseMic();
      phase = "error";
      statusText = e instanceof Error ? e.message : "Нет доступа к микрофону";
      window.protokolDesktop?.setDictationState?.(false);
      scheduleHide(2800);
    }
  }

  function stopRecording() {
    if (timer) {
      clearInterval(timer);
      timer = null;
    }
    window.protokolDesktop?.setDictationState?.(false);
    if (recorder && recorder.state !== "inactive") {
      phase = "transcribing";
      statusText = "Расшифровка…";
      recorder.stop();
    }
  }

  function cancelRecording() {
    clearTimers();
    window.protokolDesktop?.setDictationState?.(false);
    if (recorder && recorder.state !== "inactive") {
      recorder.onstop = null;
      recorder.stop();
    }
    releaseMic();
    chunks = [];
    phase = "idle";
    window.protokolDesktop?.hideDictationOverlay?.();
  }

  async function finishRecording() {
    const blob = new Blob(chunks, { type: recorder?.mimeType || "audio/webm" });
    releaseMic();
    chunks = [];
    if (blob.size < 256) {
      phase = "idle";
      window.protokolDesktop?.hideDictationOverlay?.();
      return;
    }
    try {
      const res = await dictateAudio(blob);
      const text = (res.text || "").trim();
      if (!text) {
        phase = "done";
        statusText = "Речь не распознана";
        scheduleHide(1800);
        return;
      }
      const delivery = await window.protokolDesktop?.deliverDictation?.(text);
      phase = "done";
      statusText = delivery?.pasted ? "Вставлено" : "Скопировано в буфер";
      scheduleHide(2000);
    } catch (e) {
      phase = "error";
      statusText = e instanceof Error ? e.message : "Ошибка распознавания";
      scheduleHide(2800);
    }
  }

  function handleToggle() {
    if (phase === "recording") {
      stopRecording();
    } else if (phase === "idle" || phase === "done" || phase === "error") {
      void startRecording();
    }
  }

  function handleStart() {
    if (phase === "idle" || phase === "done" || phase === "error") {
      void startRecording();
    }
  }

  function handleStop() {
    if (phase !== "recording") return;
    if (Date.now() - startedAtMs < 250) {
      cancelRecording();
      return;
    }
    stopRecording();
  }

  function fmt(sec: number): string {
    const m = Math.floor(sec / 60);
    const s = sec % 60;
    return `${m}:${String(s).padStart(2, "0")}`;
  }

  onMount(() => {
    document.documentElement.style.background = "transparent";
    document.body.style.background = "transparent";
    unsubToggle = window.protokolDesktop?.onDictationToggle?.(handleToggle) ?? null;
    unsubStart = window.protokolDesktop?.onDictationStart?.(handleStart) ?? null;
    unsubStop = window.protokolDesktop?.onDictationStop?.(handleStop) ?? null;
  });

  onDestroy(() => {
    clearTimers();
    releaseMic();
    unsubToggle?.();
    unsubStart?.();
    unsubStop?.();
  });
</script>

<div class="flex h-screen w-screen items-center justify-center bg-transparent p-2 select-none">
  <div
    class="flex items-center gap-3 rounded-full border border-line bg-surface/95 px-4 py-2 text-ink shadow-xl backdrop-blur"
  >
    <span
      class="flex h-7 w-7 shrink-0 items-center justify-center rounded-full {phase === 'recording'
        ? 'bg-danger text-white animate-pulse'
        : 'bg-accent/20 text-accent'}"
    >
      <Mic class="h-3.5 w-3.5" />
    </span>

    <div class="min-w-0">
      <div class="flex items-center gap-2 text-xs font-semibold">
        <span>{statusText || "Протокол"}</span>
        {#if phase === "recording"}
          <span class="tabular-nums text-ink-soft">{fmt(seconds)}</span>
        {/if}
      </div>
    </div>

    {#if phase === "recording"}
      <button
        type="button"
        class="rounded-full bg-surface-2 p-1.5 text-ink hover:bg-line"
        title="Остановить и вставить"
        on:click={stopRecording}
      >
        <Square class="h-3 w-3 fill-current" />
      </button>
      <button
        type="button"
        class="rounded-full p-1 text-ink-faint hover:bg-surface-2 hover:text-ink"
        title="Отменить"
        on:click={cancelRecording}
      >
        <X class="h-3.5 w-3.5" />
      </button>
    {/if}
  </div>
</div>
