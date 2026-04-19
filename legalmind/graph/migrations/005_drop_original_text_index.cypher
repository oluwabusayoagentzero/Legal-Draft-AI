// LegalMind — Drop RANGE index on original_text
// RANGE indexes have an ~8KB property size limit which breaks
// ingestion of large documents.  The field is a large text blob
// and was never a good candidate for RANGE indexing.

DROP INDEX doc_original_text_exists IF EXISTS;
