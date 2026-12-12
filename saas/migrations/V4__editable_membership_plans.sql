-- A revision protects against stale forms and marks the first administrator save.
ALTER TABLE plans ADD COLUMN revision INT UNSIGNED NOT NULL DEFAULT 0;

-- Preserve the label on each purchase, including pending orders at upgrade time.
ALTER TABLE orders ADD COLUMN plan_name VARCHAR(40) NULL;
UPDATE orders o JOIN plans p ON o.plan = p.code SET o.plan_name = p.name;
ALTER TABLE orders MODIFY COLUMN plan_name VARCHAR(40) NOT NULL;

GRANT UPDATE (name, cents, accounts, gib, ai, revision) ON jhub.plans TO 'jhub_app'@'%';
