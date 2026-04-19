// LegalMind — Neo4j Schema Initialization
// Run this migration to set up all node constraints and indexes

// ============================================================
// UNIQUENESS CONSTRAINTS
// ============================================================
CREATE CONSTRAINT doc_id_unique IF NOT EXISTS
FOR (d:Document) REQUIRE d.doc_id IS UNIQUE;

CREATE CONSTRAINT clause_id_unique IF NOT EXISTS
FOR (c:Clause) REQUIRE c.clause_id IS UNIQUE;

CREATE CONSTRAINT party_id_unique IF NOT EXISTS
FOR (p:Party) REQUIRE p.party_id IS UNIQUE;

CREATE CONSTRAINT section_id_unique IF NOT EXISTS
FOR (s:Section) REQUIRE s.section_id IS UNIQUE;

CREATE CONSTRAINT obligation_id_unique IF NOT EXISTS
FOR (o:Obligation) REQUIRE o.obligation_id IS UNIQUE;

CREATE CONSTRAINT right_id_unique IF NOT EXISTS
FOR (r:Right) REQUIRE r.right_id IS UNIQUE;

CREATE CONSTRAINT playbook_id_unique IF NOT EXISTS
FOR (pb:Playbook) REQUIRE pb.playbook_id IS UNIQUE;

CREATE CONSTRAINT playbook_rule_id_unique IF NOT EXISTS
FOR (pr:PlaybookRule) REQUIRE pr.rule_id IS UNIQUE;

CREATE CONSTRAINT legal_term_unique IF NOT EXISTS
FOR (lt:LegalTerm) REQUIRE (lt.term, lt.scope_doc_id) IS UNIQUE;

// ============================================================
// INDEXES — Node property lookups
// ============================================================

// Document
CREATE INDEX doc_type_idx IF NOT EXISTS
FOR (d:Document) ON (d.type);

CREATE INDEX doc_status_idx IF NOT EXISTS
FOR (d:Document) ON (d.status);

CREATE INDEX doc_jurisdiction_idx IF NOT EXISTS
FOR (d:Document) ON (d.jurisdiction);

CREATE INDEX doc_org_idx IF NOT EXISTS
FOR (d:Document) ON (d.org_id);

// Clause
CREATE INDEX clause_type_idx IF NOT EXISTS
FOR (c:Clause) ON (c.type);

CREATE INDEX clause_is_template_idx IF NOT EXISTS
FOR (c:Clause) ON (c.is_template);

CREATE INDEX clause_risk_level_idx IF NOT EXISTS
FOR (c:Clause) ON (c.risk_level);

CREATE INDEX clause_source_doc_idx IF NOT EXISTS
FOR (c:Clause) ON (c.source_doc_id);

CREATE INDEX clause_jurisdiction_idx IF NOT EXISTS
FOR (c:Clause) ON (c.jurisdiction);

// Party
CREATE INDEX party_name_idx IF NOT EXISTS
FOR (p:Party) ON (p.name);

CREATE INDEX party_role_idx IF NOT EXISTS
FOR (p:Party) ON (p.role);

// Section
CREATE INDEX section_parent_doc_idx IF NOT EXISTS
FOR (s:Section) ON (s.parent_doc_id);

// Jurisdiction
CREATE INDEX jurisdiction_country_idx IF NOT EXISTS
FOR (j:Jurisdiction) ON (j.country);

// Playbook
CREATE INDEX playbook_doc_type_idx IF NOT EXISTS
FOR (pb:Playbook) ON (pb.doc_type);

// PlaybookRule
CREATE INDEX playbook_rule_type_idx IF NOT EXISTS
FOR (pr:PlaybookRule) ON (pr.rule_type);

CREATE INDEX playbook_rule_clause_type_idx IF NOT EXISTS
FOR (pr:PlaybookRule) ON (pr.clause_type);
