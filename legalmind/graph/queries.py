"""
LegalMind — Cypher Query Templates

All Neo4j Cypher queries used across ingestion, querying, and drafting.
"""

# ============================================================
# Document CRUD
# ============================================================

CREATE_DOCUMENT = """
MERGE (d:Document {doc_id: $doc_id})
SET d.type = $type,
    d.title = $title,
    d.file_name = $file_name,
    d.page_count = $page_count,
    d.content_hash = $content_hash,
    d.effective_date = $effective_date,
    d.governing_law = $governing_law,
    d.jurisdiction = $jurisdiction,
    d.status = $status,
    d.source = $source,
    d.created_at = datetime(),
    d.org_id = $org_id,
    d.style_summary = $style_summary,
    d.original_text = $original_text
RETURN d
"""

FIND_DUPLICATE_BY_FILE = """
MATCH (d:Document)
WHERE d.content_hash = $content_hash
  AND d.file_name = $file_name
  AND ($page_count IS NULL OR d.page_count = $page_count)
OPTIONAL MATCH (d)-[:HAS_SECTION]->()-[:CONTAINS_CLAUSE]->(c:Clause)
WITH d, count(c) AS clause_count
RETURN d.doc_id, d.title, d.type, d.jurisdiction, d.page_count, d.file_name, d.created_at, 
       clause_count, d.is_template AS is_template, 
       d.original_text IS NOT NULL AS has_original_text
LIMIT 1
"""

GET_DOCUMENT = """
MATCH (d:Document {doc_id: $doc_id})
RETURN d
"""

DELETE_DOCUMENT = """
MATCH (d:Document {doc_id: $doc_id})
OPTIONAL MATCH (d)-[r1:HAS_PARTY]->(p:Party)
OPTIONAL MATCH (d)-[r2:HAS_SECTION]->(s:Section)
OPTIONAL MATCH (s)-[r3:CONTAINS_CLAUSE]->(c:Clause)
OPTIONAL MATCH (c)-[r4]->(target)
WHERE type(r4) IN ['REFERENCES', 'DEPENDS_ON', 'CONFLICTS_WITH', 'DEFINES', 'OBLIGATES', 'GRANTS_RIGHT_TO', 'HAS_CONFLICT']
DETACH DELETE d, p, s, c, target
RETURN true AS deleted
"""

GET_DOCUMENT_STYLE = """
MATCH (d:Document {doc_id: $doc_id})
OPTIONAL MATCH (d)-[:HAS_SECTION]->()-[:CONTAINS_CLAUSE]->(c:Clause)
WITH d, count(c) AS clause_count
RETURN d.style_summary AS style_summary, d.type AS doc_type, d.title AS title, 
       d.original_text AS original_text, clause_count
"""

GET_DOCUMENT_CLAUSES = """
MATCH (d:Document {doc_id: $doc_id})-[:HAS_SECTION]->(s:Section)-[:CONTAINS_CLAUSE]->(c:Clause)
RETURN c.clause_id AS clause_id, c.type AS clause_type, c.summary AS summary, 
       c.text AS text, s.title AS section_title, s.number AS section_number
ORDER BY s.number, c.type
"""

LIST_DOCUMENTS = """
MATCH (d:Document)
WHERE d.org_id = $org_id OR $org_id IS NULL
RETURN d
ORDER BY d.created_at DESC
LIMIT $limit
"""

# ============================================================
# Party CRUD
# ============================================================

CREATE_PARTY = """
MERGE (p:Party {party_id: $party_id})
SET p.name = $name,
    p.role = $role,
    p.entity_type = $entity_type,
    p.jurisdiction = $jurisdiction
RETURN p
"""

LINK_DOCUMENT_PARTY = """
MATCH (d:Document {doc_id: $doc_id})
MATCH (p:Party {party_id: $party_id})
MERGE (d)-[:HAS_PARTY]->(p)
"""

# ============================================================
# Section CRUD
# ============================================================

CREATE_SECTION = """
MERGE (s:Section {section_id: $section_id})
SET s.title = $title,
    s.number = $number,
    s.parent_doc_id = $parent_doc_id
RETURN s
"""

LINK_DOCUMENT_SECTION = """
MATCH (d:Document {doc_id: $doc_id})
MATCH (s:Section {section_id: $section_id})
MERGE (d)-[:HAS_SECTION]->(s)
"""

# ============================================================
# Clause CRUD
# ============================================================

CREATE_CLAUSE = """
MERGE (c:Clause {clause_id: $clause_id})
SET c.type = $type,
    c.text = $text,
    c.summary = $summary,
    c.risk_level = $risk_level,
    c.section_num = $section_num,
    c.is_template = $is_template,
    c.jurisdiction = $jurisdiction,
    c.source_doc_id = $source_doc_id,
    c.regulatory_checked = $regulatory_checked,
    c.last_regulation_check = $last_regulation_check
RETURN c
"""

LINK_SECTION_CLAUSE = """
MATCH (s:Section {section_id: $section_id})
MATCH (c:Clause {clause_id: $clause_id})
MERGE (s)-[:CONTAINS_CLAUSE]->(c)
"""

# ============================================================
# Relationship Creation
# ============================================================

CREATE_CLAUSE_RELATIONSHIP = """
MATCH (c1:Clause {clause_id: $from_clause_id})
MATCH (c2:Clause {clause_id: $to_clause_id})
CALL apoc.merge.relationship(c1, $relation_type, {}, {}, c2) YIELD rel
RETURN rel
"""

LINK_CLAUSE_OBLIGATES_PARTY = """
MATCH (c:Clause {clause_id: $clause_id})
MATCH (p:Party {party_id: $party_id})
MERGE (c)-[:OBLIGATES {deadline: $deadline}]->(p)
"""

LINK_CLAUSE_GRANTS_RIGHT = """
MATCH (c:Clause {clause_id: $clause_id})
MATCH (p:Party {party_id: $party_id})
MERGE (c)-[:GRANTS_RIGHT_TO]->(p)
"""

# ============================================================
# Legal Term
# ============================================================

CREATE_LEGAL_TERM = """
MERGE (lt:LegalTerm {term: $term, scope_doc_id: $scope_doc_id})
SET lt.definition = $definition
RETURN lt
"""

LINK_CLAUSE_DEFINES_TERM = """
MATCH (c:Clause {clause_id: $clause_id})
MATCH (lt:LegalTerm {term: $term, scope_doc_id: $scope_doc_id})
MERGE (c)-[:DEFINES]->(lt)
"""

# ============================================================
# Jurisdiction
# ============================================================

MERGE_JURISDICTION = """
MERGE (j:Jurisdiction {country: $country, state: $state})
SET j.governing_statutes = $governing_statutes,
    j.last_updated = datetime()
RETURN j
"""

LINK_DOCUMENT_JURISDICTION = """
MATCH (d:Document {doc_id: $doc_id})
MATCH (j:Jurisdiction {country: $country, state: $state})
MERGE (d)-[:GOVERNED_BY]->(j)
"""

# ============================================================
# Regulation
# ============================================================

CREATE_REGULATION = """
MERGE (r:Regulation {regulation_id: $regulation_id})
SET r.title = $title,
    r.jurisdiction = $jurisdiction,
    r.source_url = $source_url,
    r.effective_date = $effective_date,
    r.summary = $summary,
    r.full_text = $full_text,
    r.last_fetched = datetime(),
    r.affects_clause_types = $affects_clause_types
RETURN r
"""

GET_CACHED_REGULATION = """
MATCH (r:Regulation)
WHERE r.jurisdiction = $jurisdiction
AND $clause_type IN r.affects_clause_types
AND r.last_fetched > datetime() - duration('P' + $ttl_days + 'D')
RETURN r
ORDER BY r.last_fetched DESC
LIMIT 1
"""

LINK_JURISDICTION_REGULATION = """
MATCH (j:Jurisdiction {country: $country})
MATCH (r:Regulation {regulation_id: $regulation_id})
MERGE (j)-[:HAS_REGULATION]->(r)
"""

# ============================================================
# Regulation Conflict
# ============================================================

CREATE_REGULATION_CONFLICT = """
MERGE (rc:RegulationConflict {conflict_id: $conflict_id})
SET rc.clause_id = $clause_id,
    rc.regulation_id = $regulation_id,
    rc.severity = $severity,
    rc.conflict_description = $conflict_description,
    rc.recommended_fix = $recommended_fix,
    rc.status = $status
RETURN rc
"""

LINK_CLAUSE_CONFLICT = """
MATCH (c:Clause {clause_id: $clause_id})
MATCH (rc:RegulationConflict {conflict_id: $conflict_id})
MERGE (c)-[:HAS_CONFLICT]->(rc)
"""

LINK_CONFLICT_REGULATION = """
MATCH (rc:RegulationConflict {conflict_id: $conflict_id})
MATCH (r:Regulation {regulation_id: $regulation_id})
MERGE (rc)-[:REFERENCES_REGULATION]->(r)
"""

UPDATE_CONFLICT_STATUS = """
MATCH (rc:RegulationConflict {conflict_id: $conflict_id})
SET rc.status = $status
RETURN rc
"""

# ============================================================
# Playbook
# ============================================================

CREATE_PLAYBOOK = """
MERGE (pb:Playbook {playbook_id: $playbook_id})
SET pb.name = $name,
    pb.doc_type = $doc_type,
    pb.version = $version,
    pb.source = $source,
    pb.jurisdiction = $jurisdiction
RETURN pb
"""

CREATE_PLAYBOOK_RULE = """
MERGE (pr:PlaybookRule {rule_id: $rule_id})
SET pr.rule_type = $rule_type,
    pr.clause_type = $clause_type,
    pr.condition = $condition,
    pr.description = $description,
    pr.risk_flag = $risk_flag
RETURN pr
"""

LINK_PLAYBOOK_RULE = """
MATCH (pb:Playbook {playbook_id: $playbook_id})
MATCH (pr:PlaybookRule {rule_id: $rule_id})
MERGE (pb)-[:HAS_RULE]->(pr)
"""

FIND_DUPLICATE_PLAYBOOK = """
MATCH (pb:Playbook)
WHERE pb.name = $playbook_name
   OR (pb.doc_type = $doc_type AND pb.jurisdiction = $jurisdiction)
OPTIONAL MATCH (pb)-[:HAS_RULE]->(pr:PlaybookRule)
WITH pb, count(pr) AS rule_count
RETURN pb.playbook_id AS playbook_id,
       pb.name AS name,
       pb.doc_type AS doc_type,
       pb.version AS version,
       pb.source AS source,
       pb.jurisdiction AS jurisdiction,
       rule_count
LIMIT 1
"""

GET_PLAYBOOKS_BY_TYPE = """
MATCH (pb:Playbook)
WHERE ($doc_type IS NULL OR pb.doc_type = $doc_type)
  AND ($jurisdiction IS NULL OR pb.jurisdiction IS NULL OR pb.jurisdiction = $jurisdiction)
OPTIONAL MATCH (pb)-[:HAS_RULE]->(pr:PlaybookRule)
WITH pb, collect(pr) AS rules
RETURN pb.playbook_id AS playbook_id,
       pb.name AS name,
       pb.doc_type AS doc_type,
       pb.jurisdiction AS jurisdiction,
       pb.version AS version,
       pb.source AS source,
       [r IN rules | {
           rule_id: r.rule_id,
           rule_type: r.rule_type,
           clause_type: r.clause_type,
           condition: r.condition,
           description: r.description,
           risk_flag: r.risk_flag
       }] AS rules
ORDER BY pb.source ASC
"""

DELETE_PLAYBOOK = """
MATCH (pb:Playbook {playbook_id: $playbook_id})
OPTIONAL MATCH (pb)-[r:HAS_RULE]->(pr:PlaybookRule)
DETACH DELETE pb, pr
RETURN true AS deleted
"""

# ============================================================
# Query Agent — Traversal Queries
# ============================================================

TRAVERSE_REFERENCES = """
MATCH (c:Clause {clause_id: $clause_id})-[:REFERENCES|DEPENDS_ON*1..5]->(ref:Clause)
RETURN DISTINCT ref
"""

GET_PARTY_OBLIGATIONS = """
MATCH (c:Clause)-[rel:OBLIGATES]->(p:Party {name: $party_name})
WHERE ($doc_id IS NULL OR c.source_doc_id = $doc_id)
OPTIONAL MATCH (c)-[:DEPENDS_ON]->(cond:Clause)
RETURN c.clause_id AS clause_id,
       c.text AS text,
       c.type AS type,
       c.risk_level AS risk_level,
       rel.deadline AS deadline,
       cond.text AS condition_text
"""

GET_PARTY_RIGHTS = """
MATCH (c:Clause)-[:GRANTS_RIGHT_TO]->(p:Party {name: $party_name})
WHERE ($doc_id IS NULL OR c.source_doc_id = $doc_id)
RETURN c.clause_id AS clause_id,
       c.text AS text,
       c.type AS type
"""

GET_CLAUSES_BY_TYPE = """
MATCH (c:Clause)
WHERE toLower(c.type) = toLower($clause_type)
AND ($doc_type IS NULL OR c.source_doc_id IN [(d:Document {type: $doc_type})-[:HAS_SECTION]->()-[:CONTAINS_CLAUSE]->(cc) | cc.clause_id])
AND ($risk_level IS NULL OR c.risk_level = $risk_level)
RETURN c
ORDER BY c.risk_level ASC
"""

GET_TEMPLATE_CLAUSES = """
MATCH (c:Clause {is_template: true})
WHERE toLower(c.type) = toLower($clause_type)
AND ($jurisdiction IS NULL OR c.jurisdiction IS NULL OR c.jurisdiction = $jurisdiction)
RETURN c
ORDER BY c.risk_level ASC
LIMIT $limit
"""

DETECT_CONFLICTS = """
MATCH (c1:Clause)-[:CONFLICTS_WITH]->(c2:Clause)
WHERE c1.clause_id IN $clause_ids
AND c2.clause_id IN $clause_ids
RETURN c1.clause_id AS clause_a_id,
       c1.type AS clause_a_type,
       c1.summary AS clause_a_summary,
       c2.clause_id AS clause_b_id,
       c2.type AS clause_b_type,
       c2.summary AS clause_b_summary
"""

CHECK_CLAUSE_DEPENDENCIES = """
MATCH (c:Clause)-[:DEPENDS_ON]->(dep:Clause)
WHERE c.clause_id IN $selected_clause_ids
AND NOT dep.clause_id IN $selected_clause_ids
RETURN c.clause_id AS clause_id,
       c.type AS clause_type,
       dep.clause_id AS missing_dep_id,
       dep.type AS missing_dep_type,
       dep.summary AS missing_dep_summary
"""

DOCUMENT_SIMILARITY = """
MATCH (d1:Document {doc_id: $doc_id_a})-[:HAS_SECTION]->()-[:CONTAINS_CLAUSE]->(c1:Clause)
MATCH (d2:Document {doc_id: $doc_id_b})-[:HAS_SECTION]->()-[:CONTAINS_CLAUSE]->(c2:Clause)
WHERE c1.type = c2.type
AND ($clause_types IS NULL OR c1.type IN $clause_types)
RETURN c1.type AS clause_type,
       c1.clause_id AS doc_a_clause_id,
       c1.text AS doc_a_text,
       c1.risk_level AS doc_a_risk,
       c2.clause_id AS doc_b_clause_id,
       c2.text AS doc_b_text,
       c2.risk_level AS doc_b_risk
ORDER BY c1.type
"""

# ============================================================
# Graph Visualization
# ============================================================

DOCUMENT_GRAPH = """
MATCH (d:Document {doc_id: $doc_id})
OPTIONAL MATCH (d)-[r1:HAS_PARTY]->(p:Party)
OPTIONAL MATCH (d)-[r2:HAS_SECTION]->(s:Section)
OPTIONAL MATCH (s)-[r3:CONTAINS_CLAUSE]->(c:Clause)
OPTIONAL MATCH (c)-[r4]->(target)
WHERE type(r4) IN ['REFERENCES', 'DEPENDS_ON', 'CONFLICTS_WITH', 'DEFINES', 'OBLIGATES', 'GRANTS_RIGHT_TO']
RETURN d, p, s, c, r1, r2, r3, r4, target
"""

# ============================================================
# Schema Migration Runner
# ============================================================

RUN_MIGRATION = """
// Placeholder — migrations are loaded from .cypher files
// and executed sequentially by the migration runner
"""
