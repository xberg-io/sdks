import { readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import ts from "typescript";

const directory = process.argv[2];
if (!directory) throw new Error("Usage: node align-generated.mjs <generated-directory>");

function member(members, name) {
  const matches = members.filter((value) => value.name?.text === name);
  if (matches.length !== 1) throw new Error(`Expected exactly one declaration for ${name}`);
  return matches[0];
}

// ~keep These schema corrections reflect current Rust deserialization: omitted keys and
// defaulted shaded-row and skip-upscale flags are accepted, as are legacy boolean Tesseract thresholds.
for (const tier of ["api", "pro"]) {
  const path = join(directory, `${tier}.d.ts`);
  const source = readFileSync(path, "utf8");
  const parsed = ts.createSourceFile(path, source, ts.ScriptTarget.Latest, true);
  const components = member(parsed.statements, "components");
  const schemas = member(components.members, "schemas");
  const edits = [];

  const property = (schema, name, expectedType, optional) => {
    const declaration = member(member(schemas.type.members, schema).type.members, name);
    if (declaration.type.getText(parsed) !== expectedType || Boolean(declaration.questionToken) !== optional) {
      throw new Error(`Unexpected generated declaration: ${tier}.${schema}.${name}`);
    }
    return declaration;
  };

  const threshold = property("TesseractConfig", "thresholding_method", "number", false);
  edits.push({
    start: threshold.type.getStart(parsed),
    end: threshold.type.end,
    text: "number | boolean",
  });

  const shadedRows = property("ImagePreprocessingConfig", "normalize_shaded_rows", "boolean", false);
  edits.push({ start: shadedRows.name.end, end: shadedRows.name.end, text: "?" });

  if (tier === "pro") {
    const skipUpscale = property("ImagePreprocessingConfig", "skip_upscale", "boolean", false);
    edits.push({ start: skipUpscale.name.end, end: skipUpscale.name.end, text: "?" });
  }

  const llm = member(schemas.type.members, "LlmConfig").type;
  if (tier === "api") {
    // ~keep Keep accepting options authored for older servers. The released
    // Enterprise server validates its keyed and self-hosted variants itself.
    if (!ts.isIntersectionTypeNode(llm) || llm.types.length !== 2 || !ts.isTypeLiteralNode(llm.types[0])) {
      throw new Error("Unexpected generated declaration: api.LlmConfig");
    }
    const apiKey = member(llm.types[0].members, "api_key");
    if (apiKey.type.getText(parsed) !== "string" || !apiKey.questionToken) {
      throw new Error("Unexpected generated declaration: api.LlmConfig.api_key");
    }
    edits.push({ start: llm.types[0].end, end: llm.end, text: "" });
  } else {
    property("LlmConfig", "api_key", "string", true);
  }

  let updated = source;
  for (const edit of edits.sort((left, right) => right.start - left.start)) {
    updated = updated.slice(0, edit.start) + edit.text + updated.slice(edit.end);
  }
  writeFileSync(path, updated, "utf8");
}
