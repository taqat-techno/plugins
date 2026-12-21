---
description: Render a composition of the current Remotion project to MP4, WebM or GIF
argument-hint: '[CompositionId] [--format mp4|webm|gif] [--quality draft|balanced|high|max]'
---

# /remotion:render

Use the `remotion-video` skill's Rendering workflow with `$ARGUMENTS`. With no
arguments, read the compositions in `src/Root.tsx`: when there is one, render it;
when there are several, list them and ask which one (genuine ambiguity). Quality
defaults to balanced MP4 to `out/<CompositionId>.mp4`.

If the output file already exists, the render replaces it; say so in the report.
