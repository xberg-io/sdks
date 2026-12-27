import type { ExtractedDocument, ExtractionConfig, JobStatus, components, proComponents } from "../src/index.js";

export const recoveredDocument: ExtractedDocument = {
  content: "Recovered invoice total 125.50",
  mime_type: "application/pdf",
  metadata: {},
  tables: [],
  ocr_page_failures: [{ page: 1, error: "synthetic timeout", recovered: true }],
  pages: [{ page_number: 1, content: "Recovered invoice total 125.50", native_content: "Invoice total 125.50" }],
};
export const sharedOcrConfig: ExtractionConfig = {
  ocr: { backend: "paddleocr", paddle_ocr_settings: { device: "cpu", threads: 2 } },
};
// ~keep The shared document type must hold what either product answers, archive children included.
export function acceptsEnterpriseDocument(document: components["schemas"]["ExtractedDocument"]): ExtractedDocument {
  return document;
}
export function acceptsProDocument(document: proComponents["schemas"]["ExtractedDocument"]): ExtractedDocument {
  return document;
}
export function readElementNotes(document: ExtractedDocument): Record<string, string>[] {
  // @ts-expect-error -- ~keep Pro may omit `additional`, so reading it without a fallback must not compile.
  const unchecked: Record<string, string>[] = (document.elements ?? []).map((element) => element.metadata.additional);
  return unchecked;
}
export const jobStatuses: JobStatus[] = ["awaiting_upload", "completed_with_errors"];

// @ts-expect-error -- ~keep xberg#2041 defines this reference as omission-only, not nullable.
export const enterpriseNullRake: components["schemas"]["KeywordConfig"]["rake_params"] = null;
// @ts-expect-error -- ~keep xberg#2041 defines this reference as omission-only, not nullable.
export const enterpriseNullYake: components["schemas"]["KeywordConfig"]["yake_params"] = null;
// @ts-expect-error -- ~keep xberg#2041 defines this reference as omission-only, not nullable.
export const enterpriseNullPreprocessing: components["schemas"]["TesseractConfig"]["preprocessing"] = null;
// @ts-expect-error -- ~keep xberg#2041 defines this reference as omission-only, not nullable.
export const proNullRake: proComponents["schemas"]["KeywordConfig"]["rake_params"] = null;
// @ts-expect-error -- ~keep xberg#2041 defines this reference as omission-only, not nullable.
export const proNullYake: proComponents["schemas"]["KeywordConfig"]["yake_params"] = null;
// @ts-expect-error -- ~keep xberg#2041 defines this reference as omission-only, not nullable.
export const proNullPreprocessing: proComponents["schemas"]["TesseractConfig"]["preprocessing"] = null;

export const enterprisePresentRake: components["schemas"]["KeywordConfig"]["rake_params"] = {
  min_word_length: 2,
  max_words_per_phrase: 3,
};
export const enterprisePresentYake: components["schemas"]["KeywordConfig"]["yake_params"] = { window_size: 2 };
export const proPresentRake: proComponents["schemas"]["KeywordConfig"]["rake_params"] = enterprisePresentRake;
export const proPresentYake: proComponents["schemas"]["KeywordConfig"]["yake_params"] = enterprisePresentYake;
export const enterprisePresentPreprocessing: components["schemas"]["TesseractConfig"]["preprocessing"] = {
  auto_rotate: false,
  binarization_method: "otsu",
  contrast_enhance: false,
  denoise: false,
  deskew: true,
  invert_colors: false,
  target_dpi: 300,
};
export const proPresentPreprocessing: proComponents["schemas"]["TesseractConfig"]["preprocessing"] =
  enterprisePresentPreprocessing;

export const enterpriseNativeContentPages: components["schemas"]["PageConfig"][] = [
  { extract_pages: true, keep_native_content: true },
  { extract_pages: true, keep_native_content: false },
  { extract_pages: true },
];
export const proNativeContentPages: proComponents["schemas"]["PageConfig"][] = [
  { extract_pages: true, keep_native_content: true },
  { extract_pages: true, keep_native_content: false },
  { extract_pages: true },
];
// @ts-expect-error -- ~keep The optional native-content flag accepts booleans, not strings.
export const invalidNativeContentFlag: components["schemas"]["PageConfig"]["keep_native_content"] = "true";
