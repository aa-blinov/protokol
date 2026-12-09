<script lang="ts">
  import { t } from "../i18n";
  import { Mic, Square, X } from "@lucide/svelte";
  import { onDestroy, onMount } from "svelte";
  import { dictateAudio, getSettings } from "../../api";
  import { loadSounds, playCueKind, prefetchSounds, type SoundsState } from "../sounds";

  type Phase = "idle" | "recording" | "transcribing" | "done" | "error";

  let phase: Phase = "idle";
  let seconds = 0;
  let statusText = "";
  let bars: number[] = [0.2, 0.25, 0.3, 0.25, 0.2, 0.25, 0.2];
  let timer: ReturnType<typeof setInterval> | null = null;
  let meterTimer: ReturnType<typeof setInterval> | null = null;
  let hideTimer: ReturnType<typeof setTimeout> | null = null;
  let recorder: MediaRecorder | null = null;
  let stream: MediaStream | null = null;
  let audioCtx: AudioContext | null = null;
  let chunks: Blob[] = [];
  let startedAtMs = 0;
  let minHoldMs = 200;
  // Zero means no limit. A key held under a palm records the room for as long as
  // the key stays down, and nobody reads an hour of it.
  let maxSeconds = 300;
  // The pair the cues play from. Read once at mount and again on every start,
  // because the settings screen may have changed it while the overlay sat
  // hidden; `null` means the sounds endpoint did not answer, and then the
  // dictation stays silent rather than falling back to a tone nobody chose.
  let cueSounds: SoundsState | null = null;
  let silentNow = false;
  // `startRecording` opens the microphone asynchronously, and a quick tap releases
  // the key before it has. Without these two the release found `phase` still idle,
  // did nothing, and the recording stayed on with no key held.
  let starting = false;
  let stopRequested = false;
  let unsubToggle: (() => void) | null = null;
  let unsubStart: (() => void) | null = null;
  let unsubStop: (() => void) | null = null;
  let unsubCancel: (() => void) | null = null;

  function inQuietHours(enabled: boolean | undefined, startStr: string | undefined, endStr: string | undefined): boolean {
    if (!enabled) return false;
    const parseMin = (v: string | undefined, fallback: number) => {
      const m = /^(\d{1,2}):(\d{2})$/.exec((v || "").trim());
      if (!m) return fallback;
      return Math.min(23, Number(m[1])) * 60 + Math.min(59, Number(m[2]));
    };
    const start = parseMin(startStr, 22 * 60);
    const end = parseMin(endStr, 8 * 60);
    const now = new Date();
    const cur = now.getHours() * 60 + now.getMinutes();
    if (start <= end) return cur >= start && cur < end;
    return cur >= start || cur < end;
  }

  function playCue(kind: "start" | "stop" | "cancel") {
    if (silentNow || !cueSounds) return;
    playCueKind(cueSounds, kind);
  }

  function clearTimers() {
    if (timer) {
      clearInterval(timer);
      timer = null;
    }
    if (meterTimer) {
      clearInterval(meterTimer);
      meterTimer = null;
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

  async function openMicStream(deviceId: string): Promise<MediaStream> {
    if (deviceId) {
      try {
        return await navigator.mediaDevices.getUserMedia({ audio: { deviceId: { exact: deviceId } } });
      } catch {
        /* fallback to default mic if previously selected device was unplugged */
      }
    }
    return navigator.mediaDevices.getUserMedia({ audio: true });
  }

  async function startRecording() {
    if (starting || phase === "recording" || phase === "transcribing") return;
    starting = true;
    stopRequested = false;
    // Measured from the key press, not from the moment the microphone answered:
    // opening it takes a few hundred milliseconds and would flatter every tap.
    startedAtMs = Date.now();
    clearTimers();
    chunks = [];
    seconds = 0;
    bars = [0.2, 0.25, 0.3, 0.25, 0.2, 0.25, 0.2];
    const [cfg, loaded] = await Promise.all([
      getSettings().catch(() => null),
      loadSounds().catch(() => null),
    ]);
    if (loaded) {
      cueSounds = loaded;
      prefetchSounds(loaded);
    }
    minHoldMs = typeof cfg?.dictation_min_hold_ms === "number" ? cfg.dictation_min_hold_ms : 200;
    maxSeconds = typeof cfg?.dictation_max_seconds === "number" ? cfg.dictation_max_seconds : 300;
    const quiet = inQuietHours(
      cfg?.dictation_quiet_hours_enabled,
      cfg?.dictation_quiet_hours_start,
      cfg?.dictation_quiet_hours_end,
    );
    silentNow = quiet || loaded?.theme === "none";
    const micId = (cfg?.dictation_mic_id || "").trim();

    try {
      stream = await openMicStream(micId);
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
      phase = "recording";
      starting = false;
      statusText = t('Идёт диктовка…');
      playCue("start");
      window.protokolDesktop?.setDictationState?.(true);
      void checkAccessibility();
      if (stopRequested) {
        stopRequested = false;
        handleStop();
        return;
      }
      timer = setInterval(() => {
        seconds += 1;
        // The limit ends the dictation the same way the key would, so the text
        // already spoken is still transcribed instead of being thrown away.
        if (maxSeconds > 0 && seconds >= maxSeconds) {
          statusText = t('Предел длительности — останавливаем');
          stopRecording();
        }
      }, 1000);

      try {
        audioCtx = new AudioContext();
        const source = audioCtx.createMediaStreamSource(stream);
        const analyser = audioCtx.createAnalyser();
        analyser.fftSize = 256;
        source.connect(analyser);
        const buf = new Uint8Array(analyser.frequencyBinCount);
        const timeBuf = new Uint8Array(analyser.fftSize);
        let heardSpeech = false;
        let silentSince = 0;
        const silenceMode = cfg?.dictation_mode === "silence";

        meterTimer = setInterval(() => {
          if (phase !== "recording") return;
          analyser.getByteFrequencyData(buf);
          const nextBars: number[] = [];
          const stride = Math.max(1, Math.floor(buf.length / 7));
          for (let i = 0; i < 7; i += 1) {
            const v = buf[Math.min(buf.length - 1, i * stride)] / 255;
            nextBars.push(Math.max(0.18, Math.min(1, v * 1.45)));
          }
          bars = nextBars;

          if (silenceMode) {
            analyser.getByteTimeDomainData(timeBuf);
            let sum = 0;
            for (let i = 0; i < timeBuf.length; i += 1) {
              const v = (timeBuf[i] - 128) / 128;
              sum += v * v;
            }
            const rms = Math.sqrt(sum / timeBuf.length);
            if (rms > 0.025) {
              heardSpeech = true;
              silentSince = 0;
            } else if (heardSpeech || Date.now() - startedAtMs > 2500) {
              if (!silentSince) silentSince = Date.now();
              if (Date.now() - silentSince >= 1600) stopRecording();
            }
          }
        }, 85);
      } catch {
        /* ignore AudioContext errors */
      }
    } catch (e) {
      starting = false;
      releaseMic();
      phase = "error";
      statusText = e instanceof Error ? e.message : t('Нет доступа к микрофону');
      window.protokolDesktop?.setDictationState?.(false);
      scheduleHide(2800);
    }
  }

  // Accessibility is what lets the text be pasted at the cursor. It is asked for here,
  // when a dictation actually starts, instead of blocking the first launch: without it
  // the dictation still works and the text lands on the clipboard. Asked once per run of
  // the overlay, so a person who said no is not prompted on every key press.
  let axMissing = false;
  let axAsked = false;

  async function checkAccessibility() {
    const bridge = window.protokolDesktop;
    if (!bridge?.getPermissionsStatus) return;
    try {
      const status = await bridge.getPermissionsStatus();
      axMissing = status.accessibility === false;
    } catch {
      return;
    }
    if (axMissing && !axAsked) {
      axAsked = true;
      // The keymon helper installs the global event monitor and therefore owns
      // the Accessibility grant. It asks macOS itself; asking for the Electron
      // process here produced a second, useless permission alert.
      statusText = t('macOS спросит доступ для keymon — это нужно для удержания клавиши и вставки.');
    }
  }

  function stopRecording() {
    clearTimers();
    window.protokolDesktop?.setDictationState?.(false);
    if (recorder && recorder.state !== "inactive") {
      playCue("stop");
      phase = "transcribing";
      statusText = t('Расшифровка…');
      recorder.stop();
    }
  }

  function cancelRecording() {
    clearTimers();
    window.protokolDesktop?.setDictationState?.(false);
    if (recorder && recorder.state !== "inactive") {
      playCue("cancel");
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
        statusText = t('Речь не распознана');
        scheduleHide(1800);
        return;
      }
      const delivery = await window.protokolDesktop?.deliverDictation?.(text);
      phase = "done";
      statusText = delivery?.pasted
        ? t('Вставлено')
        : axMissing
          ? t('Скопировано в буфер — для вставки нужен Универсальный доступ')
          : t('Скопировано в буфер');
      scheduleHide(2000);
    } catch (e) {
      phase = "error";
      statusText = e instanceof Error ? e.message : t('Ошибка распознавания');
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
    if (starting) return;
    if (phase === "idle" || phase === "done" || phase === "error") {
      void startRecording();
    }
  }

  function handleStop() {
    if (starting) {
      // The key came back up before the microphone did; the release is remembered
      // and acted on as soon as recording starts.
      stopRequested = true;
      return;
    }
    if (phase !== "recording") return;
    if (minHoldMs > 0 && Date.now() - startedAtMs < minHoldMs) {
      cancelRecording();
      return;
    }
    stopRecording();
  }

  function handleCancel() {
    if (phase === "recording") {
      cancelRecording();
    }
  }

  // The keyboard path through the overlay. The window usually floats without focus and
  // the hotkey (and the cancel key the shell listens for) drive it; when it does have
  // focus — VoiceOver moved there, or it was clicked — Return stops and pastes, Escape
  // cancels, and both buttons are reachable with Tab.
  function onOverlayKey(event: KeyboardEvent) {
    if (phase !== "recording") return;
    if (event.key === "Escape") {
      event.preventDefault();
      cancelRecording();
    } else if (event.key === "Enter" && !(event.target instanceof HTMLButtonElement)) {
      event.preventDefault();
      stopRecording();
    }
  }

  function fmt(sec: number): string {
    const m = Math.floor(sec / 60);
    const s = sec % 60;
    return `${m}:${String(s).padStart(2, "0")}`;
  }

  onMount(() => {
    document.documentElement.style.background = "transparent";
    // The window is created hidden at launch and shown on the key press, so
    // the reading and the decoding both happen long before the first cue.
    void loadSounds()
      .then((state) => {
        cueSounds = state;
        prefetchSounds(state);
      })
      .catch(() => {});
    document.body.style.background = "transparent";
    unsubToggle = window.protokolDesktop?.onDictationToggle?.(handleToggle) ?? null;
    unsubStart = window.protokolDesktop?.onDictationStart?.(handleStart) ?? null;
    unsubStop = window.protokolDesktop?.onDictationStop?.(handleStop) ?? null;
    unsubCancel = window.protokolDesktop?.onDictationCancel?.(handleCancel) ?? null;
  });

  onDestroy(() => {
    clearTimers();
    releaseMic();
    unsubToggle?.();
    unsubStart?.();
    unsubStop?.();
    unsubCancel?.();
  });
</script>

<svelte:window on:keydown={onOverlayKey} />

<div class="flex h-screen w-screen items-center justify-center bg-transparent p-2 select-none">
  <div
    class="flex items-center gap-3 rounded-full border border-line bg-surface px-4 py-2 text-ink shadow-xl"
    style="background-color: var(--bg-surface, var(--surface, #24211d)); opacity: 1;"
    role="group"
    aria-label={t('Диктовка')}
  >
    <span
      class="flex h-7 w-7 shrink-0 items-center justify-center rounded-full {phase === 'recording'
        ? 'bg-danger text-white'
        : 'bg-accent/20 text-accent'}"
    >
      <Mic class="h-3.5 w-3.5" />
    </span>

    {#if phase === "recording"}
      <div class="flex h-5 items-center gap-0.5" aria-hidden="true">
        {#each bars as level, idx (idx)}
          <span
            class="w-1 rounded-full bg-accent transition-all duration-75"
            style="height: {Math.round(level * 18)}px"
          ></span>
        {/each}
      </div>
    {/if}

    <div class="min-w-0">
      <div class="flex items-center gap-2 text-xs font-semibold">
        <!-- The phase, read out as it changes: «Идёт диктовка…», «Расшифровка…»,
             «Вставлено». The timer is left out of the region, or it would speak every second. -->
        <span role="status" aria-live="polite">{statusText || t('Protokol')}</span>
        {#if phase === "recording"}
          <span class="tabular-nums text-ink-soft" aria-hidden="true">{fmt(seconds)}</span>
        {/if}
      </div>
    </div>

    {#if phase === "recording"}
      <button
        type="button"
        class="inline-flex h-7 w-7 items-center justify-center rounded-full bg-surface-2 text-ink hover:bg-line"
        title={t('Остановить и вставить (Return)')}
        aria-label={t('Остановить и вставить')}
        on:click={stopRecording}
      >
        <Square class="h-3 w-3 fill-current" aria-hidden="true" />
      </button>
      <button
        type="button"
        class="inline-flex h-7 w-7 items-center justify-center rounded-full text-ink-faint hover:bg-surface-2 hover:text-ink"
        title={t('Отменить (Esc)')}
        aria-label={t('Отменить диктовку')}
        on:click={cancelRecording}
      >
        <X class="h-3.5 w-3.5" aria-hidden="true" />
      </button>
    {/if}
  </div>
</div>
