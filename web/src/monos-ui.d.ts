declare module "@monos/ui" {
  import type { SvelteComponent } from "svelte";
  export const Accordion: typeof SvelteComponent<any>;
  export const AlertDialog: typeof SvelteComponent<any>;
  export const Badge: typeof SvelteComponent<any>;
  export const Button: typeof SvelteComponent<any>;
  export const Card: typeof SvelteComponent<any>;
  export const Checkbox: typeof SvelteComponent<any>;
  export const Chip: typeof SvelteComponent<any>;
  export const Container: typeof SvelteComponent<any>;
  export const ContextMenu: typeof SvelteComponent<any>;
  export const EmptyState: typeof SvelteComponent<any>;
  export const FilterChip: typeof SvelteComponent<any>;
  export const IconButton: typeof SvelteComponent<any>;
  export const Modal: typeof SvelteComponent<any>;
  export const Notice: typeof SvelteComponent<any>;
  export const NumberField: typeof SvelteComponent<any>;
  export const Progress: typeof SvelteComponent<any>;
  export const RadioGroup: typeof SvelteComponent<any>;
  export const SearchField: typeof SvelteComponent<any>;
  export const Section: typeof SvelteComponent<any>;
  export const Select: typeof SvelteComponent<any>;
  export const Separator: typeof SvelteComponent<any>;
  export const Sidebar: typeof SvelteComponent<any>;
  export const SidebarItem: typeof SvelteComponent<any>;
  export const Spinner: typeof SvelteComponent<any>;
  export const TextArea: typeof SvelteComponent<any>;
  export const TextField: typeof SvelteComponent<any>;
  export const Toaster: typeof SvelteComponent<any>;
  export const TopBar: typeof SvelteComponent<any>;
  export function toast(options: string | {
    id?: string;
    title?: string;
    description?: string;
    tone?: "neutral" | "success" | "warning" | "danger" | "info";
    duration?: number;
    action?: { label: string; onClick?: () => void } | null;
  }): string;
}
