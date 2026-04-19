// LegalMind — Add original_text field for template reference
// Stores the original parsed document text for use in drafting

// Index for faster lookups when drafting from templates
CREATE INDEX doc_original_text_exists IF NOT EXISTS
FOR (d:Document) ON (d.original_text);
