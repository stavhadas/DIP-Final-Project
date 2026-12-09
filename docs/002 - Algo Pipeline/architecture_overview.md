# 002 – Algo Pipeline Architecture

[← Roadmap](../roadmap.md) · Requirements: [001](../001%20-%20System%20Requirements/README.md) · Block docs: [blocks/](blocks/README.md)

## Overview / data flow

> TODO: diagram and description: camera → pipeline (worker thread) → app (app thread) → audio.

## Major stages

The major stages are pipeline [groups](../000%20-%20Infrastructure/pipeline.md#groups), and the substages are blocks. Each block links to its doc in [blocks/](blocks/README.md).

> TODO: one subsection per group, each listing its blocks `[g.n] name` with a one-line role and a link to the block doc.

## Interface to the app

> TODO: contract table of what the pipeline publishes for the game (ref `stage.output|measurement`, type, units/range). Consumed by [003 – Game](../003%20-%20Game/README.md#app-class--input-refs).

## Threading

> TODO: what runs on which thread and how the threads stay independent (see [apps.md](../000%20-%20Infrastructure/apps.md)).

## Debug & tuning

> TODO: which stages, overlays and channels to watch, and the tuning order.

## Course-material mapping

> TODO: which course subjects each stage uses.
