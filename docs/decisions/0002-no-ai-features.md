# 0002 — No AI features

**Date:** 2026-08-26. **Status:** in force, absolute.

**Context.** Presence once had AI image generation, AI import of documents,
AI infographics, and stored API keys (keyring plus a `config.ini` fallback).

**Decision.** Presence converts Markdown to slides. It does not generate
images, infographics or slides from documents, and it stores no API keys. All
of it was removed: three dialogs, two generation libraries, the key storage,
the AI settings pages and the `[ai]` dependency group.

**Consequences.** Do not propose work that brings any of it back. Features are
judged against "Markdown in, slides out".
