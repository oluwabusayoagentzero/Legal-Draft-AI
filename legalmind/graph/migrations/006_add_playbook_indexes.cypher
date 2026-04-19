// LegalMind — Add Playbook lookup indexes
// Supports duplicate detection (FIND_DUPLICATE_PLAYBOOK) and
// playbook-by-type filtering (GET_PLAYBOOKS_BY_TYPE) queries
// added for the playbook upload UI feature.

// Playbook name index — used in duplicate detection (match by name)
CREATE INDEX playbook_name_idx IF NOT EXISTS
FOR (pb:Playbook) ON (pb.name);

// Playbook jurisdiction index — used in duplicate detection
// (match by doc_type + jurisdiction) and type-based lookups
CREATE INDEX playbook_jurisdiction_idx IF NOT EXISTS
FOR (pb:Playbook) ON (pb.jurisdiction);

// Playbook source index — used to sort uploaded vs system playbooks
CREATE INDEX playbook_source_idx IF NOT EXISTS
FOR (pb:Playbook) ON (pb.source);
