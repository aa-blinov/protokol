<script lang="ts">
  export let client:
    | "claude-code"
    | "claude-desktop"
    | "codex"
    | "cursor"
    | "opencode"
    | "agy"
    | "windsurf"
    | "gemini-cli"
    | "vscode";
  export let className = "h-3.5 w-3.5 shrink-0";
</script>

{#if client === "claude-code"}
  <svg viewBox="0 0 24 24" fill="none" class={className} aria-hidden="true">
    <path
      d="M12 2.5v4.2M12 17.3v4.2M4.9 6.6l3.6 2.1M15.5 15.3l3.6 2.1M4.9 17.4l3.6-2.1M15.5 8.7l3.6-2.1"
      stroke="currentColor"
      stroke-width="2"
      stroke-linecap="round"
    />
    <path d="M9.5 10.2l2 1.8-2 1.8M12.5 13.8h2.5" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" />
  </svg>
{:else if client === "claude-desktop"}
  <svg viewBox="0 0 24 24" fill="none" class={className} aria-hidden="true">
    <path
      d="M12 2.5v19M3.8 7.25l16.4 9.5M20.2 7.25l-16.4 9.5"
      stroke="currentColor"
      stroke-width="2"
      stroke-linecap="round"
    />
    <circle cx="12" cy="12" r="2.2" fill="currentColor" />
  </svg>
{:else if client === "codex"}
  <svg viewBox="0 0 24 24" fill="none" class={className} aria-hidden="true">
    <path
      d="M12 2.8l7.5 4.3v9.8L12 21.2l-7.5-4.3V7.1L12 2.8z"
      stroke="currentColor"
      stroke-width="1.8"
      stroke-linejoin="round"
    />
    <path d="M8.8 10l2.4 2-2.4 2M12.5 14h2.8" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" />
  </svg>
{:else if client === "cursor"}
  <svg viewBox="0 0 24 24" fill="none" class={className} aria-hidden="true">
    <path
      d="M12 2.5L20.5 7.4v9.2L12 21.5 3.5 16.6V7.4L12 2.5z"
      stroke="currentColor"
      stroke-width="1.8"
      stroke-linejoin="round"
    />
    <path d="M12 2.5V12m0 0l8.5-4.6M12 12l-8.5 4.6" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round" />
    <path d="M12 12l5.2 3-5.2 3.2V12z" fill="currentColor" />
  </svg>
{:else if client === "opencode"}
  <svg viewBox="0 0 24 24" fill="none" class={className} aria-hidden="true">
    <rect x="3.5" y="4.5" width="17" height="15" rx="3" stroke="currentColor" stroke-width="1.8" />
    <path d="M9 9.5L6.5 12 9 14.5M15 9.5l2.5 2.5-2.5 2.5M12.8 8.8l-1.6 6.4" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" />
  </svg>
{:else if client === "agy"}
  <svg viewBox="0 0 24 24" fill="none" class={className} aria-hidden="true">
    <path
      d="M12 3.2L4.2 19.5h3.5l1.8-4h5l1.8 4h3.5L12 3.2z"
      stroke="currentColor"
      stroke-width="1.8"
      stroke-linejoin="round"
    />
    <path d="M10.4 12.6L12 8.8l1.6 3.8h-3.2z" fill="currentColor" />
    <ellipse cx="12" cy="14" rx="9" ry="3.2" transform="rotate(-18 12 14)" stroke="currentColor" stroke-width="1.3" opacity="0.7" />
  </svg>
{:else if client === "windsurf"}
  <svg viewBox="0 0 24 24" fill="none" class={className} aria-hidden="true">
    <path
      d="M3.5 15.5c2.2-5 5.2-8.5 8.5-10.5-1.2 4-.6 7.5 1.8 10.5M9.5 16.5c2.1-3.8 4.6-6.6 7.8-8.5-1 3.2-.4 6 1.7 8.5"
      stroke="currentColor"
      stroke-width="2"
      stroke-linecap="round"
      stroke-linejoin="round"
    />
    <path d="M3 19h18" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" />
  </svg>
{:else if client === "gemini-cli"}
  <svg viewBox="0 0 24 24" fill="none" class={className} aria-hidden="true">
    <path
      d="M12 2.5c.9 5.1 4.4 8.6 9.5 9.5-5.1.9-8.6 4.4-9.5 9.5-.9-5.1-4.4-8.6-9.5-9.5 5.1-.9 8.6-4.4 9.5-9.5z"
      stroke="currentColor"
      stroke-width="1.8"
      stroke-linejoin="round"
    />
  </svg>
{:else}
  <svg viewBox="0 0 24 24" fill="none" class={className} aria-hidden="true">
    <path
      d="M17.5 3.2L8.8 11.4 4.6 8.2 3 9.4l4.2 3.1L3 15.6l1.6 1.2 4.2-3.2 8.7 8.2 3.5-1.7V4.9l-3.5-1.7z"
      stroke="currentColor"
      stroke-width="1.7"
      stroke-linejoin="round"
    />
    <path d="M17.5 7.4v9.2L12.6 12l4.9-4.6z" fill="currentColor" opacity="0.25" />
  </svg>
{/if}
