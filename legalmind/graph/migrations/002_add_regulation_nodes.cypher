// LegalMind — V2 Regulation Nodes Migration
// Adds constraints and indexes for Regulation and RegulationConflict nodes

// ============================================================
// UNIQUENESS CONSTRAINTS
// ============================================================
CREATE CONSTRAINT regulation_id_unique IF NOT EXISTS
FOR (r:Regulation) REQUIRE r.regulation_id IS UNIQUE;

CREATE CONSTRAINT conflict_id_unique IF NOT EXISTS
FOR (rc:RegulationConflict) REQUIRE rc.conflict_id IS UNIQUE;

// ============================================================
// INDEXES
// ============================================================

// Regulation
CREATE INDEX regulation_jurisdiction_idx IF NOT EXISTS
FOR (r:Regulation) ON (r.jurisdiction);

CREATE INDEX regulation_last_fetched_idx IF NOT EXISTS
FOR (r:Regulation) ON (r.last_fetched);

CREATE INDEX regulation_clause_types_idx IF NOT EXISTS
FOR (r:Regulation) ON (r.affects_clause_types);

// RegulationConflict
CREATE INDEX conflict_status_idx IF NOT EXISTS
FOR (rc:RegulationConflict) ON (rc.status);

CREATE INDEX conflict_severity_idx IF NOT EXISTS
FOR (rc:RegulationConflict) ON (rc.severity);

CREATE INDEX conflict_clause_idx IF NOT EXISTS
FOR (rc:RegulationConflict) ON (rc.clause_id);
