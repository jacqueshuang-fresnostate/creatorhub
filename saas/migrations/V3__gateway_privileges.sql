-- Runtime cannot manage users, change DDL, edit plans or rewrite Flyway history.
GRANT SELECT, UPDATE ON jhub.portal_state TO 'jhub_app'@'%';
GRANT SELECT ON jhub.plans TO 'jhub_app'@'%';
GRANT SELECT, INSERT, UPDATE ON jhub.owners TO 'jhub_app'@'%';
GRANT SELECT, INSERT, DELETE ON jhub.sessions TO 'jhub_app'@'%';
GRANT SELECT, INSERT ON jhub.audit TO 'jhub_app'@'%';
GRANT SELECT, INSERT, UPDATE ON jhub.invites TO 'jhub_app'@'%';
GRANT SELECT, INSERT, UPDATE, DELETE ON jhub.mail_codes TO 'jhub_app'@'%';
GRANT SELECT, INSERT, DELETE ON jhub.mail_requests TO 'jhub_app'@'%';
GRANT SELECT, INSERT, UPDATE ON jhub.orders TO 'jhub_app'@'%';
GRANT SELECT, INSERT ON jhub.payment_events TO 'jhub_app'@'%';
GRANT SELECT, INSERT, UPDATE ON jhub.ai_usage TO 'jhub_app'@'%';
