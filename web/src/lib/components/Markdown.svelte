<script lang="ts">
  export let text = "";

  type Block =
    | { kind: "h2"; text: string }
    | { kind: "h3"; text: string }
    | { kind: "ul"; items: string[] }
    | { kind: "p"; text: string };

  function parseBlocks(src: string): Block[] {
    const blocks: Block[] = [];
    let list: string[] = [];
    const flushList = () => {
      if (list.length) {
        blocks.push({ kind: "ul", items: list });
        list = [];
      }
    };
    for (const raw of src.split("\n")) {
      const line = raw.trimEnd();
      if (!line.trim()) {
        flushList();
        continue;
      }
      if (line.startsWith("### ")) {
        flushList();
        blocks.push({ kind: "h3", text: line.slice(4) });
      } else if (line.startsWith("## ") || line.startsWith("# ")) {
        flushList();
        blocks.push({ kind: "h2", text: line.replace(/^#+\s+/, "") });
      } else if (/^[-*•]\s+/.test(line.trim())) {
        list.push(line.trim().replace(/^[-*•]\s+/, ""));
      } else {
        flushList();
        blocks.push({ kind: "p", text: line });
      }
    }
    flushList();
    return blocks;
  }

  function inlineParts(line: string): Array<{ bold: boolean; text: string }> {
    const out: Array<{ bold: boolean; text: string }> = [];
    const re = /\*\*(.+?)\*\*/g;
    let last = 0;
    let m: RegExpExecArray | null;
    while ((m = re.exec(line)) !== null) {
      if (m.index > last) out.push({ bold: false, text: line.slice(last, m.index) });
      out.push({ bold: true, text: m[1] });
      last = m.index + m[0].length;
    }
    if (last < line.length) out.push({ bold: false, text: line.slice(last) });
    return out;
  }

  $: blocks = parseBlocks(text);
</script>

<div class="max-w-[68ch] space-y-3 text-sm leading-relaxed text-ink">
  {#each blocks as block, i (i)}
    {#if block.kind === "h2"}
      <h4 class="pt-2 text-base font-bold text-ink">{block.text}</h4>
    {:else if block.kind === "h3"}
      <h5 class="pt-1 text-sm font-bold text-ink">{block.text}</h5>
    {:else if block.kind === "ul"}
      <ul class="list-disc space-y-1 pl-5">
        {#each block.items as item, j (j)}
          <li>
            {#each inlineParts(item) as part, k (k)}
              {#if part.bold}<strong>{part.text}</strong>{:else}{part.text}{/if}
            {/each}
          </li>
        {/each}
      </ul>
    {:else}
      <p>
        {#each inlineParts(block.text) as part, k (k)}
          {#if part.bold}<strong>{part.text}</strong>{:else}{part.text}{/if}
        {/each}
      </p>
    {/if}
  {/each}
</div>
