-- ==============================================================================
-- FULL RESEED SCRIPT
-- Wipes all data and reseeds with comprehensive demo data that exercises
-- every feature: orgs, companies, all user roles, employees, customers,
-- customer notes, jobs in every status/priority, calendar scheduling,
-- employee assignments, job queue items, audit logs, and platform settings.
--
-- Run:  docker exec -i crm_calendar_db psql -U crm_user -d crm_calendar < scripts/reseed.sql
-- ==============================================================================

-- ============================================
-- 0. CLEAN SLATE — delete everything in FK order
-- ============================================
TRUNCATE TABLE
    job_history,
    token_blacklist,
    refresh_tokens,
    audit_logs,
    customer_notes,
    jobs,
    customers,
    employees,
    users,
    companies,
    organizations,
    platform_settings
CASCADE;

-- Reset sequences so IDs start from 1
ALTER SEQUENCE organizations_id_seq RESTART WITH 1;
ALTER SEQUENCE companies_id_seq RESTART WITH 1;
ALTER SEQUENCE users_id_seq RESTART WITH 1;
ALTER SEQUENCE employees_id_seq RESTART WITH 1;
ALTER SEQUENCE customers_id_seq RESTART WITH 1;
ALTER SEQUENCE customer_notes_id_seq RESTART WITH 1;
ALTER SEQUENCE jobs_id_seq RESTART WITH 1;
ALTER SEQUENCE job_history_id_seq RESTART WITH 1;
ALTER SEQUENCE refresh_tokens_id_seq RESTART WITH 1;
ALTER SEQUENCE token_blacklist_id_seq RESTART WITH 1;
ALTER SEQUENCE audit_logs_id_seq RESTART WITH 1;


-- ============================================
-- 1. PLATFORM SETTINGS
-- ============================================
INSERT INTO platform_settings (key, value, description) VALUES
    ('maintenance_mode',        '{"enabled": false}',    'When enabled is true, only superadmins can access the platform'),
    ('max_login_attempts',      '{"value": 5}',          'Maximum failed login attempts before account lockout'),
    ('session_timeout_minutes', '{"value": 30}',         'Access-token lifetime in minutes'),
    ('default_billing_plan',    '{"value": "free"}',     'Default billing plan assigned to new organizations'),
    ('platform_version',        '{"value": "1.2.0"}',    'Current platform version (superadmin reference)');


-- ============================================
-- 2. ORGANIZATIONS  (3 orgs — one per billing tier used)
-- ============================================
INSERT INTO organizations (id, name, slug, billing_email, billing_plan, max_users, max_customers, is_active, created_at, updated_at) VALUES
    (1, 'Acme Plumbing Co',       'acme-plumbing',      'billing@acmeplumbing.ie',       'professional', 25,  200, true,  NOW(), NOW()),
    (2, 'Dublin Electrical Ltd',   'dublin-electrical',   'accounts@dublinelectrical.ie',  'starter',      10,  100, true,  NOW(), NOW()),
    (3, 'Sunset Landscaping',      'sunset-landscaping',  'admin@sunsetlandscaping.ie',    'enterprise',   50,  500, true,  NOW(), NOW());

SELECT setval('organizations_id_seq', 3);


-- ============================================
-- 3. COMPANIES  (one per org)
-- ============================================
INSERT INTO companies (id, organization_id, name, address, phone, email, eircode, is_active, created_at, updated_at) VALUES
    (1, 1, 'Acme Plumbing Services',    '12 Pearse Street, Dublin 2',       '+353 1 555 0100', 'info@acmeplumbing.ie',       'D02 AB12', true, NOW(), NOW()),
    (2, 2, 'Dublin Electrical Ltd',      '88 Parnell Square, Dublin 1',      '+353 1 555 0200', 'hello@dublinelectrical.ie',  'D01 CD34', true, NOW(), NOW()),
    (3, 3, 'Sunset Landscaping & Maint', '5 The Green, Sandyford, Dublin 18','+353 1 555 0300', 'info@sunsetlandscaping.ie',  'D18 EF56', true, NOW(), NOW());

SELECT setval('companies_id_seq', 3);


-- ============================================
-- 4. USERS  (all roles represented)
--    Password hash = bcrypt of "password123" for all demo users
--    Superadmin password = "SuperAdmin123!" (same hash for convenience)
-- ============================================
-- bcrypt hash of "password123"
-- $2b$12$HyJZyi8NViS4R.tlKYvaqO/IfnFY3Iy7B41z7oy4doo9bpTXZVQJm

-- 4a. Superadmin (no owner, no company, no org)
INSERT INTO users (id, email, hashed_password, first_name, last_name, phone, role, is_active, owner_id, company_id, organization_id) VALUES
    (1, 'superadmin@system.local', '$2b$12$HyJZyi8NViS4R.tlKYvaqO/IfnFY3Iy7B41z7oy4doo9bpTXZVQJm',
     'System', 'Administrator', NULL, 'superadmin', true, NULL, NULL, NULL);

-- 4b. Org 1 — Acme Plumbing (owner + admin + manager + 2 employees + viewer)
INSERT INTO users (id, email, hashed_password, first_name, last_name, phone, role, is_active, owner_id, company_id, organization_id) VALUES
    (2, 'owner@demo.com',         '$2b$12$HyJZyi8NViS4R.tlKYvaqO/IfnFY3Iy7B41z7oy4doo9bpTXZVQJm',
     'Demo', 'Owner',        '+353 87 100 0001', 'owner',    true, 2, 1, 1),
    (3, 'admin@demo.com',         '$2b$12$HyJZyi8NViS4R.tlKYvaqO/IfnFY3Iy7B41z7oy4doo9bpTXZVQJm',
     'Sarah', 'Admin',       '+353 87 100 0002', 'admin',    true, 2, 1, 1),
    (4, 'manager@demo.com',       '$2b$12$HyJZyi8NViS4R.tlKYvaqO/IfnFY3Iy7B41z7oy4doo9bpTXZVQJm',
     'Brian', 'Manager',     '+353 87 100 0003', 'manager',  true, 2, 1, 1),
    (5, 'employee@demo.com',      '$2b$12$HyJZyi8NViS4R.tlKYvaqO/IfnFY3Iy7B41z7oy4doo9bpTXZVQJm',
     'Demo', 'Employee',     '+353 85 100 0004', 'employee', true, 2, 1, 1),
    (6, 'mike.obrien@demo.com',   '$2b$12$HyJZyi8NViS4R.tlKYvaqO/IfnFY3Iy7B41z7oy4doo9bpTXZVQJm',
     'Mike', 'O''Brien',     '+353 86 100 0005', 'employee', true, 2, 1, 1),
    (7, 'viewer@demo.com',        '$2b$12$HyJZyi8NViS4R.tlKYvaqO/IfnFY3Iy7B41z7oy4doo9bpTXZVQJm',
     'Claire', 'Viewer',     '+353 87 100 0006', 'viewer',   true, 2, 1, 1);

-- Owner self-ref is set inline (owner_id = 2 for user id = 2)

-- 4c. Org 2 — Dublin Electrical (owner + employee)
INSERT INTO users (id, email, hashed_password, first_name, last_name, phone, role, is_active, owner_id, company_id, organization_id) VALUES
    (8,  'eoin@dublinelectrical.ie',  '$2b$12$HyJZyi8NViS4R.tlKYvaqO/IfnFY3Iy7B41z7oy4doo9bpTXZVQJm',
     'Eoin', 'McCarthy',     '+353 87 200 0001', 'owner',    true, 8, 2, 2),
    (9,  'lisa@dublinelectrical.ie',  '$2b$12$HyJZyi8NViS4R.tlKYvaqO/IfnFY3Iy7B41z7oy4doo9bpTXZVQJm',
     'Lisa', 'Doyle',        '+353 86 200 0002', 'employee', true, 8, 2, 2);

-- 4d. Org 3 — Sunset Landscaping (owner + manager + employee — includes an inactive user)
INSERT INTO users (id, email, hashed_password, first_name, last_name, phone, role, is_active, owner_id, company_id, organization_id) VALUES
    (10, 'niamh@sunset.ie',          '$2b$12$HyJZyi8NViS4R.tlKYvaqO/IfnFY3Iy7B41z7oy4doo9bpTXZVQJm',
     'Niamh', 'Kelly',       '+353 87 300 0001', 'owner',    true,  10, 3, 3),
    (11, 'sean@sunset.ie',           '$2b$12$HyJZyi8NViS4R.tlKYvaqO/IfnFY3Iy7B41z7oy4doo9bpTXZVQJm',
     'Sean', 'Brennan',      '+353 86 300 0002', 'manager',  true,  10, 3, 3),
    (12, 'deactivated@sunset.ie',    '$2b$12$HyJZyi8NViS4R.tlKYvaqO/IfnFY3Iy7B41z7oy4doo9bpTXZVQJm',
     'Tom', 'Walsh',         '+353 85 300 0003', 'employee', false, 10, 3, 3);

SELECT setval('users_id_seq', 12);


-- ============================================
-- 5. EMPLOYEES  (employee records for every non-owner/non-superadmin)
-- ============================================
-- Org 1 employees
INSERT INTO employees (id, user_id, owner_id, department, position, phone, hire_date, hourly_rate, skills, notes, is_active) VALUES
    (1,  3,  2, 'Administration', 'Office Administrator',  '+353 87 100 0002', '2023-06-01', 28.00, 'Scheduling, Invoicing, Customer Relations', 'Handles all admin and scheduling', true),
    (2,  4,  2, 'Operations',     'Operations Manager',    '+353 87 100 0003', '2023-09-15', 32.00, 'Team Lead, Quality Control, Estimates',      'Manages field team and quotes',    true),
    (3,  5,  2, 'Field Work',     'Plumber',               '+353 85 100 0004', '2024-01-10', 25.00, 'Plumbing, Pipe Fitting, Boiler Repair',     'Junior plumber — 2 years experience', true),
    (4,  6,  2, 'Field Work',     'Senior Plumber',        '+353 86 100 0005', '2022-03-01', 35.50, 'Plumbing, Gas Safety, Bathroom Fitting',    'Experienced — 8 years, gas-safe certified', true),
    (5,  7,  2, 'Administration', 'Office Viewer',         '+353 87 100 0006', '2024-06-01', NULL,  NULL,                                         'Read-only access for reports', true);

-- Org 2 employees
INSERT INTO employees (id, user_id, owner_id, department, position, phone, hire_date, hourly_rate, skills, notes, is_active) VALUES
    (6,  9,  8, 'Electrical',     'Electrician',           '+353 86 200 0002', '2024-02-01', 30.00, 'Wiring, Fuse Boards, EV Chargers',          'Fully certified electrician', true);

-- Org 3 employees
INSERT INTO employees (id, user_id, owner_id, department, position, phone, hire_date, hourly_rate, skills, notes, is_active) VALUES
    (7,  11, 10, 'Landscaping',   'Crew Lead',             '+353 86 300 0002', '2023-04-01', 26.00, 'Planting, Paving, Fencing, Team Management','Leads a 3-person crew', true),
    (8,  12, 10, 'Landscaping',   'Landscaper',            '+353 85 300 0003', '2024-05-01', 18.00, 'Planting, Mowing',                          'Left the company', false);

SELECT setval('employees_id_seq', 8);


-- ============================================
-- 6. CUSTOMERS  (spread across tenants, varied data)
-- ============================================
-- Org 1 customers (6 customers — varied eircodes, companies, etc.)
INSERT INTO customers (id, owner_id, name, email, phone, address, eircode, company_name, is_active) VALUES
    (1,  2, 'John Smith',       'john.smith@example.com',     '+353 1 987 6543', '123 Main Street, Dublin 2',          'D02 XY45', 'Smith & Co.',              true),
    (2,  2, 'Sarah Murphy',     'sarah.murphy@example.com',   '+353 1 567 8901', '42 Grafton Street, Dublin 2',        'D02 VR66', NULL,                       true),
    (3,  2, 'Patrick Kelly',    'patrick.kelly@example.com',  '+353 1 234 5678', '15 Henry Street, Dublin 1',          'D01 T6F8', 'Kelly Properties',         true),
    (4,  2, 'Emma Walsh',       'emma.walsh@example.com',     '+353 21 456 7890','8 Patrick Street, Cork',             'T12 AB34', 'Walsh Interiors',          true),
    (5,  2, 'Liam Byrne',       'liam.byrne@example.com',     '+353 91 345 6789','22 Shop Street, Galway',             'H91 YX56', NULL,                       true),
    (6,  2, 'Aoife Dolan',      'aoife.dolan@example.com',    '+353 1 678 1234', '9 Baggot Street Lower, Dublin 2',    'D02 HW44', 'Dolan Design Studio',      true);

-- Org 2 customers (2 customers)
INSERT INTO customers (id, owner_id, name, email, phone, address, eircode, company_name, is_active) VALUES
    (7,  8, 'Cian Fitzgerald',  'cian@fitzgerald.ie',         '+353 1 432 1000', '61 Talbot Street, Dublin 1',         'D01 FF23', 'Fitzgerald Developments',  true),
    (8,  8, 'Mary Healy',       'mary.healy@example.com',     '+353 1 776 5432', '3 Pearse Square, Dublin 2',          'D02 GH78', NULL,                       true);

-- Org 3 customers (2 customers — one inactive)
INSERT INTO customers (id, owner_id, name, email, phone, address, eircode, company_name, is_active) VALUES
    (9,  10, 'Declan Ryan',     'declan.ryan@example.com',    '+353 1 999 8877', '14 Ailesbury Road, Dublin 4',        'D04 KL90', 'Ryan Estates',             true),
    (10, 10, 'Former Client',   'former@example.com',         '+353 1 000 0000', '1 Old Road, Bray',                   'A98 XX00', NULL,                       false);

SELECT setval('customers_id_seq', 10);


-- ============================================
-- 7. CUSTOMER NOTES (demonstrate note feature)
-- ============================================
INSERT INTO customer_notes (id, customer_id, created_by_id, content, created_at) VALUES
    (1, 1, 2, 'Initial consultation completed. Interested in full bathroom refit.', NOW() - INTERVAL '30 days'),
    (2, 1, 4, 'Quoted €4,500 for bathroom — awaiting approval.',                   NOW() - INTERVAL '25 days'),
    (3, 1, 2, 'Quote approved! Schedule for next month.',                           NOW() - INTERVAL '20 days'),
    (4, 2, 2, 'Emergency call-out — leaking pipe in kitchen. Fixed same day.',      NOW() - INTERVAL '14 days'),
    (5, 3, 5, 'Replaced radiator valves in upstairs apartment.',                    NOW() - INTERVAL '10 days'),
    (6, 4, 6, 'Site visit for new build plumbing — Cork location.',                 NOW() - INTERVAL '7 days'),
    (7, 6, 2, 'Design studio needs new bathroom fitted in office.',                 NOW() - INTERVAL '3 days'),
    (8, 7, 8, 'Full rewire quoted at €8,200. Customer considering.',                NOW() - INTERVAL '5 days'),
    (9, 9, 10,'Garden redesign — initial consultation went well.',                  NOW() - INTERVAL '2 days');

SELECT setval('customer_notes_id_seq', 9);


-- ============================================
-- 8. JOBS  (every status, every priority, mix of scheduled/unscheduled,
--           assigned/unassigned, with/without customer, across tenants)
-- ============================================

-- ---- Org 1 jobs (10 jobs covering all statuses & priorities) ----

-- Job 1: Completed job (past) — assigned, with customer
INSERT INTO jobs (id, title, description, customer_id, owner_id, assigned_employee_id, created_by_id,
                  status, priority, start_time, end_time, location, eircode, estimated_duration, actual_duration, notes, color) VALUES
    (1, 'Emergency Pipe Repair',
     'Burst pipe under kitchen sink — water damage to cabinet',
     2, 2, 4, 2,
     'completed', 'urgent',
     NOW() - INTERVAL '14 days' + TIME '09:00', NOW() - INTERVAL '14 days' + TIME '11:30',
     '42 Grafton Street, Dublin 2', 'D02 VR66', 120, 150,
     'Required replacement of 2m copper pipe section. Customer satisfied.', '#ef4444');

-- Job 2: Completed job (past) — assigned, with customer
INSERT INTO jobs (id, title, description, customer_id, owner_id, assigned_employee_id, created_by_id,
                  status, priority, start_time, end_time, location, eircode, estimated_duration, actual_duration, notes) VALUES
    (2, 'Radiator Valve Replacement',
     'Replace TRVs on 4 radiators in upstairs apartment',
     3, 2, 3, 4,
     'completed', 'normal',
     NOW() - INTERVAL '10 days' + TIME '10:00', NOW() - INTERVAL '10 days' + TIME '13:00',
     '15 Henry Street, Dublin 1', 'D01 T6F8', 180, 170,
     'All 4 valves replaced. System bled and pressure tested.');

-- Job 3: In-progress job (today) — assigned
INSERT INTO jobs (id, title, description, customer_id, owner_id, assigned_employee_id, created_by_id,
                  status, priority, start_time, end_time, location, eircode, estimated_duration, notes, color) VALUES
    (3, 'Bathroom Refit — Phase 1',
     'Strip out existing bathroom suite, prepare walls and floor',
     1, 2, 4, 2,
     'in_progress', 'high',
     CURRENT_DATE + TIME '08:00', CURRENT_DATE + TIME '17:00',
     '123 Main Street, Dublin 2', 'D02 XY45', 480,
     'Day 1 of 3-day bathroom refit job.', '#f59e0b');

-- Job 4: Scheduled job (tomorrow) — assigned
INSERT INTO jobs (id, title, description, customer_id, owner_id, assigned_employee_id, created_by_id,
                  status, priority, start_time, end_time, location, eircode, estimated_duration) VALUES
    (4, 'Bathroom Refit — Phase 2',
     'Install new bath, toilet, and basin. Tile floor.',
     1, 2, 4, 2,
     'scheduled', 'high',
     CURRENT_DATE + INTERVAL '1 day' + TIME '08:00', CURRENT_DATE + INTERVAL '1 day' + TIME '17:00',
     '123 Main Street, Dublin 2', 'D02 XY45', 480);

-- Job 5: Scheduled job (day after tomorrow) — assigned to different employee
INSERT INTO jobs (id, title, description, customer_id, owner_id, assigned_employee_id, created_by_id,
                  status, priority, start_time, end_time, location, eircode, estimated_duration) VALUES
    (5, 'Boiler Service',
     'Annual boiler service and safety check',
     5, 2, 3, 4,
     'scheduled', 'normal',
     CURRENT_DATE + INTERVAL '2 days' + TIME '09:00', CURRENT_DATE + INTERVAL '2 days' + TIME '11:00',
     '22 Shop Street, Galway', 'H91 YX56', 120);

-- Job 6: Scheduled job (next week) — assigned, Cork customer
INSERT INTO jobs (id, title, description, customer_id, owner_id, assigned_employee_id, created_by_id,
                  status, priority, start_time, end_time, location, eircode, estimated_duration, color) VALUES
    (6, 'New Build Plumbing — Site Visit',
     'Assess plumbing requirements for new build extension',
     4, 2, 6, 2,
     'scheduled', 'normal',
     CURRENT_DATE + INTERVAL '5 days' + TIME '10:00', CURRENT_DATE + INTERVAL '5 days' + TIME '12:00',
     '8 Patrick Street, Cork', 'T12 AB34', 120, '#3b82f6');

-- Job 7: Pending job (no time, no assignment — should appear in job queue)
INSERT INTO jobs (id, title, description, customer_id, owner_id, created_by_id,
                  status, priority, estimated_duration, notes) VALUES
    (7, 'Follow-up Call — Quote Approval',
     'Call Patrick Kelly to follow up on radiator quote',
     3, 2, 2,
     'pending', 'high', 30,
     'Left voicemail twice. Try again Thursday.');

-- Job 8: Pending job (no schedule — queue item)
INSERT INTO jobs (id, title, description, customer_id, owner_id, created_by_id,
                  status, priority, estimated_duration) VALUES
    (8, 'Office Bathroom Fit-Out',
     'Install new bathroom in Dolan Design Studio office',
     6, 2, 2,
     'pending', 'normal', 600);

-- Job 9: Cancelled job
INSERT INTO jobs (id, title, description, customer_id, owner_id, assigned_employee_id, created_by_id,
                  status, priority, start_time, end_time, location, estimated_duration, notes, color) VALUES
    (9, 'Outdoor Tap Installation',
     'Install outdoor garden tap with non-return valve',
     5, 2, 3, 4,
     'cancelled', 'low',
     NOW() - INTERVAL '3 days' + TIME '14:00', NOW() - INTERVAL '3 days' + TIME '16:00',
     '22 Shop Street, Galway', 120,
     'Customer cancelled — moving house.', '#6b7280');

-- Job 10: On-hold job
INSERT INTO jobs (id, title, description, customer_id, owner_id, assigned_employee_id, created_by_id,
                  status, priority, start_time, end_time, location, eircode, estimated_duration, notes) VALUES
    (10, 'Underfloor Heating Consultation',
      'Assess feasibility of underfloor heating in ground floor extension',
      1, 2, 6, 2,
      'on_hold', 'normal',
      CURRENT_DATE + INTERVAL '14 days' + TIME '09:00', CURRENT_DATE + INTERVAL '14 days' + TIME '11:00',
      '123 Main Street, Dublin 2', 'D02 XY45', 120,
      'On hold — customer waiting for architect drawings.');

-- ---- Org 2 jobs (2 jobs — Dublin Electrical) ----

INSERT INTO jobs (id, title, description, customer_id, owner_id, assigned_employee_id, created_by_id,
                  status, priority, start_time, end_time, location, eircode, estimated_duration) VALUES
    (11, 'Full House Rewire',
      'Complete rewire of 3-bed semi-detached house, including new consumer unit',
      7, 8, 6, 8,
      'scheduled', 'high',
      CURRENT_DATE + INTERVAL '3 days' + TIME '08:00', CURRENT_DATE + INTERVAL '3 days' + TIME '17:00',
      '61 Talbot Street, Dublin 1', 'D01 FF23', 480);

INSERT INTO jobs (id, title, description, customer_id, owner_id, created_by_id,
                  status, priority, estimated_duration) VALUES
    (12, 'EV Charger Enquiry',
      'Customer interested in home EV charger installation — needs site survey',
      8, 8, 8,
      'pending', 'normal', 60);

-- ---- Org 3 jobs (2 jobs — Sunset Landscaping) ----

INSERT INTO jobs (id, title, description, customer_id, owner_id, assigned_employee_id, created_by_id,
                  status, priority, start_time, end_time, location, eircode, estimated_duration, color) VALUES
    (13, 'Garden Redesign — Ailesbury Road',
      'Full garden redesign including new patio, planting beds, and lawn',
      9, 10, 7, 10,
      'scheduled', 'high',
      CURRENT_DATE + INTERVAL '7 days' + TIME '08:00', CURRENT_DATE + INTERVAL '7 days' + TIME '16:00',
      '14 Ailesbury Road, Dublin 4', 'D04 KL90', 480, '#22c55e');

INSERT INTO jobs (id, title, description, owner_id, created_by_id,
                  status, priority, estimated_duration, notes) VALUES
    (14, 'Equipment Maintenance',
      'Service all mowers and strimmers before spring season',
      10, 10,
      'pending', 'low', 240,
      'Schedule for a rainy day when outdoor work not possible.');

SELECT setval('jobs_id_seq', 14);


-- ============================================
-- 9. JOB HISTORY  (audit trail for key job changes)
-- ============================================
INSERT INTO job_history (job_id, changed_by_id, change_type, field_changed, old_value, new_value, created_at) VALUES
    -- Job 1 lifecycle
    (1, 2, 'created',        NULL,     NULL,         NULL,          NOW() - INTERVAL '15 days'),
    (1, 2, 'assigned',       'assigned_employee_id', NULL, '4',     NOW() - INTERVAL '15 days'),
    (1, 2, 'status_change',  'status', 'pending',    'scheduled',   NOW() - INTERVAL '14 days' + TIME '07:00'),
    (1, 4, 'status_change',  'status', 'scheduled',  'in_progress', NOW() - INTERVAL '14 days' + TIME '09:00'),
    (1, 4, 'status_change',  'status', 'in_progress','completed',   NOW() - INTERVAL '14 days' + TIME '11:30'),

    -- Job 2 lifecycle
    (2, 4, 'created',        NULL,     NULL,         NULL,          NOW() - INTERVAL '12 days'),
    (2, 4, 'assigned',       'assigned_employee_id', NULL, '3',     NOW() - INTERVAL '11 days'),
    (2, 4, 'status_change',  'status', 'pending',    'scheduled',   NOW() - INTERVAL '10 days' + TIME '08:00'),
    (2, 3, 'status_change',  'status', 'scheduled',  'in_progress', NOW() - INTERVAL '10 days' + TIME '10:00'),
    (2, 3, 'status_change',  'status', 'in_progress','completed',   NOW() - INTERVAL '10 days' + TIME '13:00'),

    -- Job 3 started today
    (3, 2, 'created',        NULL,     NULL,         NULL,          NOW() - INTERVAL '5 days'),
    (3, 2, 'assigned',       'assigned_employee_id', NULL, '4',     NOW() - INTERVAL '5 days'),
    (3, 2, 'status_change',  'status', 'pending',    'scheduled',   NOW() - INTERVAL '4 days'),
    (3, 4, 'status_change',  'status', 'scheduled',  'in_progress', CURRENT_DATE + TIME '08:15'),

    -- Job 9 cancelled
    (9, 4, 'created',        NULL,     NULL,         NULL,          NOW() - INTERVAL '7 days'),
    (9, 4, 'status_change',  'status', 'pending',    'scheduled',   NOW() - INTERVAL '5 days'),
    (9, 2, 'status_change',  'status', 'scheduled',  'cancelled',   NOW() - INTERVAL '3 days');


-- ============================================
-- 10. AUDIT LOGS  (platform-level audit trail)
-- ============================================
INSERT INTO audit_logs (timestamp, actor_id, actor_email, actor_role, action, resource_type, resource_id, details, organization_id) VALUES
    (NOW() - INTERVAL '60 days', 1, 'superadmin@system.local', 'superadmin', 'organization.create',  'organization', '1', '{"name":"Acme Plumbing Co"}'::jsonb,        1),
    (NOW() - INTERVAL '60 days', 1, 'superadmin@system.local', 'superadmin', 'organization.create',  'organization', '2', '{"name":"Dublin Electrical Ltd"}'::jsonb,    2),
    (NOW() - INTERVAL '45 days', 1, 'superadmin@system.local', 'superadmin', 'organization.create',  'organization', '3', '{"name":"Sunset Landscaping"}'::jsonb,       3),
    (NOW() - INTERVAL '30 days', 1, 'superadmin@system.local', 'superadmin', 'user.view',            'user',         '2', '{"reason":"Routine check"}'::jsonb,          1),
    (NOW() - INTERVAL '20 days', 1, 'superadmin@system.local', 'superadmin', 'settings.update',      'setting',      'platform_version', '{"old":"1.1.0","new":"1.2.0"}'::jsonb, NULL),
    (NOW() - INTERVAL '10 days', 1, 'superadmin@system.local', 'superadmin', 'user.impersonate',     'user',         '2', '{"target_email":"owner@demo.com"}'::jsonb,   1),
    (NOW() - INTERVAL '1 day',   1, 'superadmin@system.local', 'superadmin', 'system.seed',          'platform',     NULL, '{"message":"Database reseeded with comprehensive demo data"}'::jsonb, NULL);


-- ============================================
-- 11. VERIFICATION — print counts
-- ============================================
SELECT '--- SEED VERIFICATION ---' AS info;
SELECT 'platform_settings' AS entity, COUNT(*) AS count FROM platform_settings
UNION ALL SELECT 'organizations',   COUNT(*) FROM organizations
UNION ALL SELECT 'companies',       COUNT(*) FROM companies
UNION ALL SELECT 'users',           COUNT(*) FROM users
UNION ALL SELECT 'employees',       COUNT(*) FROM employees
UNION ALL SELECT 'customers',       COUNT(*) FROM customers
UNION ALL SELECT 'customer_notes',  COUNT(*) FROM customer_notes
UNION ALL SELECT 'jobs',            COUNT(*) FROM jobs
UNION ALL SELECT 'job_history',     COUNT(*) FROM job_history
UNION ALL SELECT 'audit_logs',      COUNT(*) FROM audit_logs
ORDER BY entity;
