-- ==============================================================================
-- Seed script: Platform settings, organizations, employees, and customers
-- Run: docker exec -i crm_calendar_db psql -U crm_user -d crm_calendar < scripts/seed-admin-data.sql
-- ==============================================================================

-- 1. Create platform_settings table if it does not exist
CREATE TABLE IF NOT EXISTS platform_settings (
    key VARCHAR(100) PRIMARY KEY,
    value JSON,
    description TEXT,
    updated_by INTEGER REFERENCES users(id),
    updated_at TIMESTAMP DEFAULT NOW()
);

-- 2. Seed default platform settings
INSERT INTO platform_settings (key, value, description, updated_at) VALUES
    ('maintenance_mode', '{"enabled": false}', 'Toggle maintenance mode (blocks all non-superadmin logins)', NOW()),
    ('max_login_attempts', '{"value": 5}', 'Maximum failed login attempts before account lockout', NOW()),
    ('session_timeout_minutes', '{"value": 30}', 'Access token expiry in minutes', NOW()),
    ('default_billing_plan', '{"value": "free"}', 'Default billing plan for new organizations', NOW())
ON CONFLICT (key) DO NOTHING;

-- 3. Seed two organizations
INSERT INTO organizations (name, slug, billing_email, billing_plan, max_users, max_customers, is_active, created_at, updated_at) VALUES
    ('Acme Plumbing Co', 'acme-plumbing', 'billing@acmeplumbing.com', 'professional', 25, 200, true, NOW(), NOW()),
    ('Dublin Electrical Ltd', 'dublin-electrical', 'accounts@dublinelectrical.ie', 'starter', 10, 100, true, NOW(), NOW())
ON CONFLICT (slug) DO NOTHING;

-- 4. Link existing owner and employee users to the first organization
UPDATE users
SET organization_id = (SELECT id FROM organizations WHERE slug = 'acme-plumbing' LIMIT 1)
WHERE email IN ('owner@demo.com', 'employee@demo.com')
  AND organization_id IS NULL;

-- 5. Seed additional employees (create users first, then employee records)
-- Employee 2: Jane Smith (manager)
INSERT INTO users (email, hashed_password, first_name, last_name, phone, role, is_active, owner_id, company_id, organization_id, created_at, updated_at)
SELECT 'jane.smith@demo.com',
       '$2b$12$LJ3m4ys3GZxkGiYMkZbuLeYo7tVmFk.6/bnGFELVNjBg0Ogvl44VW',
       'Jane', 'Smith', '+353 87 123 4567', 'manager', true,
       u.id,
       u.company_id,
       u.organization_id,
       NOW(), NOW()
FROM users u WHERE u.email = 'owner@demo.com'
AND NOT EXISTS (SELECT 1 FROM users WHERE email = 'jane.smith@demo.com');

INSERT INTO employees (user_id, owner_id, department, position, phone, hire_date, is_active, created_at, updated_at)
SELECT u.id, u.owner_id, 'Operations', 'Operations Manager', '+353 87 123 4567',
       '2024-03-15', true, NOW(), NOW()
FROM users u WHERE u.email = 'jane.smith@demo.com'
AND NOT EXISTS (SELECT 1 FROM employees WHERE user_id = u.id);

-- Employee 3: Mike O'Brien (employee)
INSERT INTO users (email, hashed_password, first_name, last_name, phone, role, is_active, owner_id, company_id, organization_id, created_at, updated_at)
SELECT 'mike.obrien@demo.com',
       '$2b$12$LJ3m4ys3GZxkGiYMkZbuLeYo7tVmFk.6/bnGFELVNjBg0Ogvl44VW',
       'Mike', 'O''Brien', '+353 86 234 5678', 'employee', true,
       u.id,
       u.company_id,
       u.organization_id,
       NOW(), NOW()
FROM users u WHERE u.email = 'owner@demo.com'
AND NOT EXISTS (SELECT 1 FROM users WHERE email = 'mike.obrien@demo.com');

INSERT INTO employees (user_id, owner_id, department, position, phone, hire_date, is_active, created_at, updated_at)
SELECT u.id, u.owner_id, 'Field Work', 'Senior Plumber', '+353 86 234 5678',
       '2023-11-01', true, NOW(), NOW()
FROM users u WHERE u.email = 'mike.obrien@demo.com'
AND NOT EXISTS (SELECT 1 FROM employees WHERE user_id = u.id);

-- 6. Seed customers (linked to the owner)
INSERT INTO customers (name, email, phone, address, eircode, owner_id, created_at, updated_at)
SELECT 'Sarah Murphy', 'sarah.murphy@example.com', '+353 1 567 8901', '42 Grafton Street, Dublin 2', 'D02 VR66',
       u.id, NOW(), NOW()
FROM users u WHERE u.email = 'owner@demo.com'
AND NOT EXISTS (SELECT 1 FROM customers WHERE email = 'sarah.murphy@example.com');

INSERT INTO customers (name, email, phone, address, eircode, owner_id, created_at, updated_at)
SELECT 'Patrick Kelly', 'patrick.kelly@example.com', '+353 1 234 5678', '15 Henry Street, Dublin 1', 'D01 T6F8',
       u.id, NOW(), NOW()
FROM users u WHERE u.email = 'owner@demo.com'
AND NOT EXISTS (SELECT 1 FROM customers WHERE email = 'patrick.kelly@example.com');

INSERT INTO customers (name, email, phone, address, eircode, owner_id, created_at, updated_at)
SELECT 'Emma Walsh', 'emma.walsh@example.com', '+353 21 456 7890', '8 Patrick Street, Cork', 'T12 AB34',
       u.id, NOW(), NOW()
FROM users u WHERE u.email = 'owner@demo.com'
AND NOT EXISTS (SELECT 1 FROM customers WHERE email = 'emma.walsh@example.com');

INSERT INTO customers (name, email, phone, address, eircode, owner_id, created_at, updated_at)
SELECT 'Liam Byrne', 'liam.byrne@example.com', '+353 91 345 6789', '22 Shop Street, Galway', 'H91 YX56',
       u.id, NOW(), NOW()
FROM users u WHERE u.email = 'owner@demo.com'
AND NOT EXISTS (SELECT 1 FROM customers WHERE email = 'liam.byrne@example.com');

-- 7. Seed a sample audit log entry
INSERT INTO audit_logs (timestamp, actor_id, actor_email, actor_role, action, resource_type, details)
SELECT NOW(),
       u.id, u.email, 'superadmin', 'system.seed', 'platform',
       '{"message": "Initial platform data seeded"}'::json
FROM users u WHERE u.email = 'superadmin@system.local'
AND NOT EXISTS (SELECT 1 FROM audit_logs WHERE action = 'system.seed');

-- 8. Verify seeded data
SELECT 'platform_settings' AS table_name, COUNT(*) FROM platform_settings
UNION ALL SELECT 'organizations', COUNT(*) FROM organizations
UNION ALL SELECT 'users', COUNT(*) FROM users
UNION ALL SELECT 'employees', COUNT(*) FROM employees
UNION ALL SELECT 'customers', COUNT(*) FROM customers
UNION ALL SELECT 'audit_logs', COUNT(*) FROM audit_logs;
