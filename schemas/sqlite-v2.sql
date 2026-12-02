PRAGMA foreign_keys = ON;

CREATE TABLE metadata (
  key TEXT PRIMARY KEY,
  value TEXT NOT NULL
) WITHOUT ROWID;

CREATE TABLE regions (
  code TEXT PRIMARY KEY,
  parent_code TEXT REFERENCES regions(code),
  name_raw TEXT NOT NULL,
  name_url TEXT NOT NULL
) WITHOUT ROWID;

CREATE TABLE sources (
  id TEXT PRIMARY KEY,
  organization_raw TEXT NOT NULL,
  title_raw TEXT NOT NULL,
  region_code TEXT NOT NULL REFERENCES regions(code),
  url TEXT NOT NULL,
  reuse TEXT NOT NULL,
  license_id TEXT,
  license_url TEXT,
  attribution TEXT,
  record_json TEXT NOT NULL
) WITHOUT ROWID;

CREATE TABLE coverage (
  id TEXT PRIMARY KEY,
  layer TEXT NOT NULL,
  source_id TEXT NOT NULL REFERENCES sources(id),
  region_code TEXT NOT NULL REFERENCES regions(code),
  starts_on TEXT NOT NULL,
  ends_on TEXT NOT NULL,
  status TEXT NOT NULL,
  checked_on TEXT NOT NULL,
  note TEXT NOT NULL,
  event_types_json TEXT NOT NULL
) WITHOUT ROWID;

CREATE TABLE activities (
  id TEXT PRIMARY KEY,
  layer TEXT NOT NULL,
  source_id TEXT NOT NULL REFERENCES sources(id),
  event_type TEXT NOT NULL,
  species_code TEXT NOT NULL,
  status TEXT NOT NULL,
  duplicate_of TEXT REFERENCES activities(id) DEFERRABLE INITIALLY DEFERRED,
  prefecture_code TEXT REFERENCES regions(code),
  municipality_code TEXT REFERENCES regions(code),
  date_start TEXT,
  date_end TEXT,
  date_precision TEXT NOT NULL,
  location_precision TEXT NOT NULL,
  latitude REAL,
  longitude REAL,
  uncertainty_m INTEGER,
  record_json TEXT NOT NULL
) WITHOUT ROWID;

CREATE TABLE habitat (
  id TEXT PRIMARY KEY,
  source_id TEXT NOT NULL REFERENCES sources(id),
  region_code TEXT NOT NULL REFERENCES regions(code),
  survey_from_year INTEGER NOT NULL,
  survey_to_year INTEGER NOT NULL,
  species_code TEXT NOT NULL,
  grid_id TEXT NOT NULL,
  observation TEXT NOT NULL,
  south REAL NOT NULL,
  north REAL NOT NULL,
  west REAL NOT NULL,
  east REAL NOT NULL,
  record_json TEXT NOT NULL
) WITHOUT ROWID;

CREATE TABLE alerts (
  id TEXT PRIMARY KEY,
  source_id TEXT NOT NULL REFERENCES sources(id),
  status TEXT NOT NULL,
  effective_from TEXT NOT NULL,
  expires_on TEXT,
  revoked_on TEXT,
  checked_on TEXT NOT NULL,
  record_json TEXT NOT NULL
) WITHOUT ROWID;

CREATE TABLE alert_regions (
  alert_id TEXT NOT NULL REFERENCES alerts(id),
  region_code TEXT NOT NULL REFERENCES regions(code),
  PRIMARY KEY (alert_id, region_code)
) WITHOUT ROWID;

CREATE TABLE translations (
  entity_type TEXT NOT NULL,
  entity_id TEXT NOT NULL,
  locale TEXT NOT NULL COLLATE NOCASE,
  text TEXT NOT NULL,
  status TEXT NOT NULL,
  provenance TEXT NOT NULL,
  updated_on TEXT NOT NULL,
  PRIMARY KEY (entity_type, entity_id, locale)
) WITHOUT ROWID;

CREATE INDEX activities_dates ON activities (status, date_start, date_end);
CREATE INDEX activities_municipality_dates ON activities (municipality_code, status, date_start);
CREATE INDEX activities_prefecture_dates ON activities (prefecture_code, status, date_start);
CREATE INDEX activities_latitude ON activities (status, latitude);
CREATE INDEX coverage_region_dates ON coverage (region_code, layer, starts_on, ends_on);
CREATE INDEX habitat_latitude_bounds ON habitat (south, north);
CREATE INDEX alert_regions_code ON alert_regions (region_code);
