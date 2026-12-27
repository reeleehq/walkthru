# acture-walkthru

The **TypeScript surface of [walkthru](https://github.com/reeleehq/walkthru)** —
a Zod schema (and its inferred types) for the *Demo Document*, the editable,
re-renderable artifact that represents a demo/tour.

The schema is generated from walkthru's Python Pydantic single source of truth, so
a Demo Document produced anywhere — Python, a renderer, a capture tool — validates
and types identically here.

```bash
npm i acture-walkthru
```

## Validate a Demo Document

```ts
import { demoDocumentSchema, type DemoDocument } from "acture-walkthru";

const doc: DemoDocument = demoDocumentSchema.parse(JSON.parse(jsonString));
// Throws on unknown cue/step kinds or wrong field types — the unions are closed,
// and the wire format is camelCase (durationMs, holdAfterMs, stepId, …).
```

## Two types, one schema

`DemoDocument` is the **post-parse** shape and `DemoDocumentInput` the **pre-parse**
one. The schema fills a lot of defaults (`kind`, `command.params`, `timing.holdAfterMs`,
`meta.schemaVersion`, …), so a value returned by `parse()` has them all — while a literal
you are *writing* may omit every one of them. Annotate accordingly:

```ts
import {
  demoDocumentSchema,
  type DemoDocument,
  type DemoDocumentInput,
} from "acture-walkthru";

// Pre-parse: omit anything the schema defaults.
const doc: DemoDocumentInput = {
  id: "demo-minimal",
  sections: [
    {
      id: "s1",
      steps: [
        { kind: "command", id: "step-1", command: { id: "app.open" },
          timing: { durationMs: 500 } },
      ],
    },
  ],
};

// Post-parse: every defaulted field is now guaranteed present.
const validated: DemoDocument = demoDocumentSchema.parse(doc);
```

## What's here

`demoDocumentSchema` (the Zod validator) and the `DemoDocument` / `DemoDocumentInput` types. There is no engine in this package: to play a Demo Document, or to assemble one from a stream of commands, use the Python package.

The Python package [`walkthru`](https://pypi.org/project/walkthru/) owns the schema
SSOT, the pure play/capture engine, and the render hand-off.

## License

MIT
