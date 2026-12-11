"""Question answering across saved meeting transcripts and summaries."""

from __future__ import annotations

import math
import re
from collections import Counter
from collections.abc import Callable
from typing import Any

import llm
import masking
import settings

Masker = Callable[[str], masking.MaskResult]

MAX_ASK_SESSIONS = 8
MAX_CONTEXT_CHARS = 24_000
MAX_EXCERPT_CHARS = 2_400

_WORD_RE = re.compile(r"[a-zа-яё0-9]{2,}", re.IGNORECASE)

ASK_SYSTEM_PROMPT = (
    "Ты отвечаешь на вопросы пользователя по его записям встреч (расшифровкам, заметкам и выжимкам). "
    "Отвечай строго на основе переданных фрагментов встреч, на русском языке, кратко и по делу. "
    "Если в записях нет ответа — честно скажи об этом. "
    "Ссылайся на источники номерами в квадратных скобках: [1], [2] и т.д. "
    "Персональные данные могут быть заменены токенами вида [PERSON_1], [PHONE_1]: "
    "сохраняй каждый токен дословно, не изменяй его форму и не придумывай замену."
)


def _mask_with_maps(text: str, maps: list[dict[str, str]]) -> str:
    """Mask ``text`` against every recording's values, one map at a time.

    Several maps are applied in turn rather than merged: merging keeps one value
    per token, and two meetings both call someone ``PERSON_1``. A value that no
    recording holds cannot be masked here, and is left alone.
    """
    out = text
    for mapping in maps:
        out = masking.mask_known(out, mapping)
    return out


def _free_token(token: str, used: set[str]) -> str:
    """A placeholder name of the same type that ``used`` does not hold.

    The number is what changes, so the type prefix stays where the rest of the
    code looks for it (`PERSON_1`, then `PERSON_2`, never `PERSON_1_2`).
    """
    kind = token.strip("[]").rsplit("_", 1)[0]
    bare = {name.strip("[]") for name in used}
    number = 1
    while f"{kind}_{number}" in bare:
        number += 1
    return f"{kind}_{number}"


def _mask_text(text: str, entity_map: dict[str, str], masker: Masker) -> tuple[str, dict[str, str]]:
    """Mask known values first, then catch PII the recording did not know about.

    A recording made while masking was off has no useful reverse map. Running the
    current masker over it is what keeps «Спросить» from sending that old raw text
    after masking has been switched back on. New tokens are renamed when they collide
    with a token already used by another recording.
    """
    def mask_prose(segment: str) -> masking.MaskResult:
        return masker(_mask_with_maps(segment, [entity_map]))

    result = masking.mask_preserving_tokens(text, mask_prose, entity_map)
    return result.masked_text, result.entity_map


def _tokens(text: str) -> list[str]:
    return [t.lower().replace("ё", "е") for t in _WORD_RE.findall(text or "")]


def _session_text(session: dict[str, Any], use_masked: bool) -> str:
    analysis = session.get("analysis") or {}
    if use_masked:
        return analysis.get("masked_text") or analysis.get("raw_text") or ""
    return analysis.get("raw_text") or analysis.get("masked_text") or ""


def _best_excerpt(text: str, query_terms: set[str], limit: int = MAX_EXCERPT_CHARS) -> str:
    if len(text) <= limit:
        return text
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if not lines:
        return text[:limit]
    if not query_terms:
        return "\n".join(lines)[:limit]

    scored: list[tuple[int, int]] = []
    for idx, line in enumerate(lines):
        hits = sum(1 for tok in _tokens(line) if tok in query_terms)
        if hits:
            scored.append((hits, idx))
    if not scored:
        return "\n".join(lines)[:limit]

    picked: set[int] = set()
    for _, idx in sorted(scored, key=lambda x: (-x[0], x[1])):
        for neighbor in range(max(0, idx - 1), min(len(lines), idx + 3)):
            picked.add(neighbor)
        if sum(len(lines[i]) + 1 for i in picked) >= limit:
            break

    out: list[str] = []
    total = 0
    for idx in sorted(picked):
        line = lines[idx]
        if total + len(line) + 1 > limit and out:
            break
        out.append(line)
        total += len(line) + 1
    return "\n".join(out)


def select_sessions(
    sessions: list[dict[str, Any]],
    question: str,
    *,
    session_ids: list[str] | None = None,
    folder: str | None = None,
    limit: int = MAX_ASK_SESSIONS,
) -> list[dict[str, Any]]:
    """Rank non-deleted sessions by relevance to ``question`` (with recency fallback)."""
    id_filter = set(session_ids) if session_ids else None
    candidates: list[dict[str, Any]] = []
    for item in sessions:
        if item.get("deletedAt"):
            continue
        if id_filter is not None and item.get("id") not in id_filter:
            continue
        if folder and folder not in ("__all__", "__trash__"):
            if folder == "__none__":
                if item.get("folder"):
                    continue
            elif item.get("folder") != folder:
                continue
        candidates.append(item)

    if not candidates:
        return []

    q_terms = set(_tokens(question))
    if not q_terms:
        return sorted(candidates, key=lambda s: s.get("createdAt") or "", reverse=True)[:limit]

    doc_tokens: list[Counter[str]] = []
    df: Counter[str] = Counter()
    for item in candidates:
        parts = [item.get("name") or "", _session_text(item, use_masked=False)]
        for summary in (item.get("summaries") or {}).values():
            if isinstance(summary, dict) and summary.get("reply"):
                parts.append(summary["reply"])
        for note in item.get("notes") or []:
            if isinstance(note, dict) and note.get("text"):
                parts.append(note["text"])
        counts = Counter(_tokens("\n".join(parts)))
        doc_tokens.append(counts)
        for term in q_terms:
            if counts.get(term, 0) > 0:
                df[term] += 1

    n_docs = len(candidates)
    scored: list[tuple[float, str, dict[str, Any]]] = []
    for item, counts in zip(candidates, doc_tokens):
        score = 0.0
        for term in q_terms:
            tf = counts.get(term, 0)
            if tf:
                idf = math.log((n_docs + 1) / (df[term] + 0.5)) + 1.0
                score += (1.0 + math.log(tf)) * idf
        scored.append((score, item.get("createdAt") or "", item))

    scored.sort(key=lambda row: (row[0], row[1]), reverse=True)
    return [row[2] for row in scored[:limit]]


def ask_meetings(
    question: str,
    sessions: list[dict[str, Any]],
    *,
    api_key: str,
    model: str,
    base_url: str,
    session_ids: list[str] | None = None,
    folder: str | None = None,
    mask_pii: bool = True,
    masker: Masker | None = None,
) -> dict[str, Any]:
    """Answer ``question`` across ``sessions`` and return answer + cited sources."""
    clean_q = question.strip()
    if not clean_q:
        raise ValueError("Введите вопрос")
    if mask_pii and masker is None:
        raise ValueError("Не настроено маскирование персональных данных.")

    selected = select_sessions(sessions, clean_q, session_ids=session_ids, folder=folder)
    if not selected:
        return {
            "answer": "Подходящих записей встреч не найдено.",
            "sources": [],
        }

    q_terms = set(_tokens(clean_q))
    merged_map: dict[str, str] = {}
    context_blocks: list[str] = []
    sources: list[dict[str, Any]] = []
    used_chars = 0

    for idx, item in enumerate(selected, start=1):
        analysis = item.get("analysis") or {}
        entity_map = analysis.get("entity_map") or {}
        if not isinstance(entity_map, dict):
            entity_map = {}
        local_map = {
            token: value
            for token, value in entity_map.items()
            if isinstance(token, str) and isinstance(value, str)
        }
        body = _session_text(item, use_masked=mask_pii)
        title = str(item.get("name") or "Встреча")
        summary_lines: list[str] = []
        notes_lines: list[str] = []
        if mask_pii:
            assert masker is not None
            body, local_map = _mask_text(body, local_map, masker)
            for mode, summary in (item.get("summaries") or {}).items():
                if not isinstance(summary, dict) or not summary.get("reply"):
                    continue
                line = f"Выжимка ({mode}): {summary['reply'][:700]}"
                line, local_map = _mask_text(line, local_map, masker)
                summary_lines.append(line)
            for note in (item.get("notes") or []):
                if not isinstance(note, dict) or not note.get("text"):
                    continue
                line = f"- {note['text']}"
                line, local_map = _mask_text(line, local_map, masker)
                notes_lines.append(line)
            title, local_map = _mask_text(title, local_map, masker)
        else:
            summary_lines = [
                f"Выжимка ({mode}): {summary['reply'][:700]}"
                for mode, summary in (item.get("summaries") or {}).items()
                if isinstance(summary, dict) and summary.get("reply")
            ]
            notes_lines = [
                f"- {note['text']}"
                for note in (item.get("notes") or [])
                if isinstance(note, dict) and note.get("text")
            ]

        # Each recording numbers its people from one, so `PERSON_1` in two
        # meetings are two people. A token that is already taken by a different
        # value is renamed in this block, or the answer would restore the wrong
        # person from another meeting.
        renamed: dict[str, str] = {}
        for token, raw_val in local_map.items():
            taken = merged_map.get(token)
            if taken is None or taken == raw_val:
                merged_map.setdefault(token, raw_val)
                continue
            fresh = _free_token(token, set(merged_map))
            renamed[token] = fresh
            merged_map[fresh] = raw_val
        block_map = {renamed.get(token, token): value for token, value in local_map.items()}
        if renamed:
            body = masking.rename_tokens(body, renamed)
            summary_lines = [masking.rename_tokens(line, renamed) for line in summary_lines]
            notes_lines = [masking.rename_tokens(line, renamed) for line in notes_lines]
            title = masking.rename_tokens(title, renamed)
        excerpt = _best_excerpt(body, q_terms)
        created_at = item.get("createdAt") or ""
        block_parts = [f"[{idx}] Встреча: {title} ({created_at})"]
        if summary_lines:
            block_parts.append("\n".join(summary_lines[:2]))
        if notes_lines:
            block_parts.append("Заметки:\n" + "\n".join(notes_lines[:8]))
        if excerpt:
            block_parts.append("Фрагмент расшифровки:\n" + excerpt)
        block = "\n".join(block_parts)

        if used_chars + len(block) > MAX_CONTEXT_CHARS and context_blocks:
            break
        context_blocks.append(block)
        used_chars += len(block)

        raw_preview = masking.unmask(excerpt[:260], block_map) if mask_pii else excerpt[:260]
        sources.append(
            {
                "index": idx,
                "session_id": item.get("id") or "",
                "name": title,
                "created_at": created_at,
                "excerpt": raw_preview.strip(),
            }
        )

    # The question is as personal as the transcripts it asks about: «что обещал
    # Петров?» carries a name, and it travels in the same prompt. Values unknown to
    # the selected recordings are masked too and restored only from the local map.
    if mask_pii:
        assert masker is not None
        masked_q, merged_map = _mask_text(clean_q, merged_map, masker)
        kept_jargon: list[str] = []
        for entry in settings.current_jargon():
            if not str(entry).strip():
                continue
            masked_entry, merged_map = _mask_text(str(entry), merged_map, masker)
            kept_jargon.append(masked_entry)
    else:
        masked_q = clean_q
        kept_jargon = []
    jargon_note = f"\nСловарь терминов и имён (пиши их точно так): {', '.join(kept_jargon)}." if kept_jargon else ""
    prompt = (
        f"Вопрос пользователя: {masked_q}{jargon_note}\n\n"
        f"Фрагменты встреч:\n" + "\n\n---\n\n".join(context_blocks)
    )
    client = llm.OpenRouterClient(api_key=api_key, base_url=base_url)
    result = client.complete(
        masked_text="",
        model=model or settings.current_model(),
        prompt=prompt,
        system=ASK_SYSTEM_PROMPT + llm.answer_language_directive(),
        material="meetings",
    )
    answer = masking.unmask(result.reply, merged_map) if mask_pii else result.reply
    return {
        "answer": answer,
        "sources": sources,
        "model": result.model,
        "tokens_in": result.tokens_in,
        "tokens_out": result.tokens_out,
    }
