/**
 * acture-walkthru — the TypeScript surface of walkthru.
 *
 * walkthru represents a demo/tour as an editable *Demo Document*. This package
 * exposes that contract on the TS side: a Zod schema generated from the Python
 * Pydantic single source of truth (`walkthru/core/schema.py`) plus its inferred
 * TypeScript types. A document produced anywhere — Python, a renderer, a capture
 * tool — can therefore be validated and typed identically in TypeScript.
 *
 * Two types, one schema: `DemoDocument` is the POST-parse shape (what
 * `demoDocumentSchema.parse(...)` returns — every defaulted field present), and
 * `DemoDocumentInput` is the PRE-parse shape (what you may pass in — defaulted
 * fields optional). Annotate literals with the latter, parse results with the
 * former.
 *
 * That is the whole package: schema and types. Playing a document and capturing
 * one are done by the Python package `walkthru`, whose `play()` and `record()`
 * are the engine (`DECISIONS.md` §D19).
 */
export { demoDocumentSchema } from "./schema.generated.js";
export type { DemoDocument, DemoDocumentInput } from "./schema.generated.js";
