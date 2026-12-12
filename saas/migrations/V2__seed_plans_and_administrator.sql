-- Never put a reusable login password or real account data in a migration.
INSERT INTO plans (code, name, cents, accounts, gib, ai, position) VALUES
    ('free',     '免费版',     0,   3,   2,    50, 1),
    ('pro',      '专业版',  9900,  20,  50,  2000, 2),
    ('business', '企业版', 39900, 100, 200, 10000, 3);
INSERT INTO owners (slot, login, label, binding, temporary)
    VALUES ('admin', 'admin', '平台管理员', LOWER(HEX(RANDOM_BYTES(32))), TRUE);
INSERT INTO portal_state (id, instance_id) VALUES (1, UUID());
