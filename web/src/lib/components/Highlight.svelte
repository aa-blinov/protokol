<script lang="ts">
  import type { Entity } from "../../api";
  import {
    buildHighlightedPieces,
    buildMaskedPieces,
    type Hit,
  } from "../highlight";

  export let text = "";
  export let mode: "highlighted" | "masked" = "highlighted";
  export let entities: Entity[] = [];
  export let entityMap: Record<string, string> = {};
  export let hits: Hit[] = [];
  export let current = 0;
  /** Show the real value behind a placeholder on hover. Off for the outbound previews. */
  export let reveal = false;

  $: pieces =
    mode === "masked"
      ? buildMaskedPieces(text, entityMap, reveal)
      : buildHighlightedPieces(text, entities, hits, current);
</script>

<span class="whitespace-pre-wrap break-words">
  {#each pieces as piece, idx (idx)}
    {#if piece.kind === "plain"}
      {piece.text}
    {:else if piece.kind === "token"}
      <span class={piece.chip} title={piece.title}>{piece.text}</span>
    {:else if piece.kind === "entity"}
      <span
        class={`${piece.chip} ${piece.hitIndex !== undefined ? (piece.current ? "hit-current" : "hit") : ""}`}
        data-hit={piece.hitIndex}
        title={piece.title}
      >{piece.text}</span>
    {:else}
      <mark class={piece.current ? "hit-current" : "hit"} data-hit={piece.hitIndex}>{piece.text}</mark>
    {/if}
  {/each}
</span>
