// LegalMind — Add document tracking fields
// Adds file_name, page_count, content_hash for duplicate detection

// Indexes for faster duplicate lookups
CREATE INDEX doc_file_name_idx IF NOT EXISTS
FOR (d:Document) ON (d.file_name);

CREATE INDEX doc_content_hash_idx IF NOT EXISTS
FOR (d:Document) ON (d.content_hash);

CREATE INDEX doc_page_count_idx IF NOT EXISTS
FOR (d:Document) ON (d.page_count);
