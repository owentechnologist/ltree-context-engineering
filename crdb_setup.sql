-- Enable LTREE (if not already enabled in your cluster/database)
--CREATE EXTENSION IF NOT EXISTS ltree; <-- unneccessary
CREATE DATABASE IF NOT EXISTS contextE;
USE contextE;
drop index if exists support_message_case_idx;
drop table if exists case_kb_xref;
drop table if exists entity_relationships;
drop table if exists support_message;
drop table if exists knowledge_base;
drop table if exists support_case;



CREATE TABLE IF NOT EXISTS knowledge_base (
  id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  source_type   STRING NOT NULL CHECK (source_type IN ('doc','runbook','faq')),
  path          LTREE  NOT NULL,        -- e.g. 'ProductA.Auth.Login'
  title         STRING NOT NULL,
  content       JSONB NOT NULL,        
  is_active     BOOL   DEFAULT TRUE,
  created_at    TIMESTAMPTZ DEFAULT now()
);


CREATE TABLE IF NOT EXISTS support_case (
  id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  external_key    STRING,          -- e.g. Zendesk/Jira ID
  title           STRING NOT NULL,
  status          STRING NOT NULL CHECK (status IN ('open','in_progress','resolved','closed')),
  primary_path    LTREE  NOT NULL, -- main system area (same taxonomy as knowledge_base.path)
  summary         STRING,
  details         JSONB,
  created_at      TIMESTAMPTZ DEFAULT now(),
  resolved_at     TIMESTAMPTZ
);


CREATE TABLE IF NOT EXISTS support_message (
  id           UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  case_id      UUID NOT NULL REFERENCES support_case(id),
  author_type  STRING NOT NULL CHECK (author_type IN ('internal','external')),
  author_id    STRING,
  created_at   TIMESTAMPTZ DEFAULT now(),
  body         STRING NOT NULL,
  is_curated   BOOL DEFAULT FALSE,
  path         LTREE      -- optional: more specific than the case primary_path
);

CREATE INDEX IF NOT EXISTS support_message_case_idx
ON support_message (case_id);


CREATE TABLE IF NOT EXISTS case_kb_xref (
  case_id   UUID NOT NULL REFERENCES support_case(id),
  kb_id     UUID NOT NULL REFERENCES knowledge_base(id),
  rel_type  STRING NOT NULL CHECK (rel_type IN ('references','based_on','contradicts','overrides')),
  PRIMARY KEY (case_id, kb_id)
);

CREATE TABLE IF NOT EXISTS entity_relationships (
  id         UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  from_kb_id UUID NOT NULL REFERENCES knowledge_base(id),
  to_kb_id   UUID NOT NULL REFERENCES knowledge_base(id),
  rel_type   STRING NOT NULL CHECK (rel_type IN ('supersedes','clarifies','contradicts','duplicates'))
);

INSERT INTO knowledge_base (source_type, path, title, content)
VALUES
  ('doc',     'ProductA.Auth',                'Auth Overview',
   '{"topic": "Authentication", "text": "High-level overview of ProductA authentication."}'::JSONB),

  ('runbook', 'ProductA.Auth.Login',          'Login Runbook',
   '{"topic": "Login", "text": "Steps to diagnose and resolve login issues."}'::JSONB),

  ('faq',     'ProductA.Auth.Login.MFA',      'MFA Login FAQ',
   '{"topic": "Device Registration","text": "Common issues around MFA codes and device registration."}'::JSONB),

  ('doc',     'ProductA.Payments',            'Payments Overview',
   '{"topic": "payments","text": "Overview of ProductA payments processing."}'::JSONB);

INSERT INTO knowledge_base (id,source_type, path, title, content)
VALUES
  ('1de1575d-53d5-4825-be4d-5f25b41d45d0','runbook', 'ProductC.Auth.Login', 'Login Runbook v2a',
   '{"topic": "MFA", "text": "To fix MFA clock skew, ensure NTP is synced."}'::JSONB)
RETURNING id AS new_login_rb_id;

-- Get the old runbook id
WITH old AS (
  SELECT id
  FROM knowledge_base
  WHERE path = 'ProductA.Auth.Login'
    AND title = 'Login Runbook'
)
INSERT INTO entity_relationships (from_kb_id, to_kb_id, rel_type)
SELECT '1de1575d-53d5-4825-be4d-5f25b41d45d0', old.id, 'supersedes'
FROM old;

INSERT INTO support_case (id,external_key, title, status, primary_path, summary, details)
VALUES (
  'e11b494e-f036-4780-a891-2ffe79710a6b',  
  'CASE-1001',
  'Users cannot log in with MFA',
  'open',
  'ProductA.Auth.Login.MFA',
  'MFA login failures for a subset of users',
  '{"topic": "MFA", "text": "Customers report MFA codes rejected even when correct."}'::JSONB
)
RETURNING id AS case_1001_id;

INSERT INTO support_message (case_id, author_type, author_id, body, is_curated, path)
VALUES
  ('e11b494e-f036-4780-a891-2ffe79710a6b', 'external', 'customer@example.com',
   'I enter the MFA code from my authenticator app but it always says invalid.', FALSE,
   'ProductA.Auth.Login.MFA'),

  ('e11b494e-f036-4780-a891-2ffe79710a6b', 'internal', 'engineer1@company.com',
   'We discovered clock skew between app servers and the MFA provider. Fix: ensure NTP sync.',
   TRUE,
   'ProductA.Auth.Login.MFA'),

  ('e11b494e-f036-4780-a891-2ffe79710a6b', 'internal', 'engineer2@company.com',
   'Also, some users had old devices registered; updating device records resolved remaining failures.',
   TRUE,
   'ProductA.Auth.Login.MFA');

-- Suppose we link to the (new) Login Runbook v2a and the MFA FAQ
INSERT INTO case_kb_xref (case_id, kb_id, rel_type)
SELECT 'e11b494e-f036-4780-a891-2ffe79710a6b', id, 'based_on'
FROM knowledge_base
WHERE path IN ('ProductA.Auth.Login', 'ProductA.Auth.Login.MFA');

-- a simple test query:
WITH lca_path AS (
    SELECT lca('ProductA.API.Checkout'::LTREE, 'ProductA.API.Dashboard'::LTREE) AS root_path
)
SELECT primary_path 
FROM support_case, lca_path
WHERE status = 'open' 
  AND primary_path <@ lca_path.root_path
LIMIT 10;
