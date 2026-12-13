-- Existing members stay owners. A team uses its owner's workspace and entitlements.
ALTER TABLE owners
    ADD COLUMN parent_slot VARCHAR(64) NULL,
    ADD INDEX team_roster (parent_slot, active, seq),
    ADD FOREIGN KEY (parent_slot) REFERENCES owners(slot),
    ADD CONSTRAINT team_workspace CHECK (parent_slot IS NULL OR workspace IS NULL);

ALTER TABLE plans
    ADD COLUMN seats INT UNSIGNED NOT NULL DEFAULT 0,
    ADD CONSTRAINT team_seats CHECK (seats <= 100 AND (code <> 'free' OR seats = 0));
UPDATE plans SET seats = 3 WHERE code = 'pro';
UPDATE plans SET seats = 10 WHERE code = 'business';
GRANT UPDATE (seats) ON jhub.plans TO 'jhub_app'@'%';

-- Opaque identities are issued by the bound workspace. No platform secrets leave it.
CREATE TABLE team_access (
    member VARCHAR(64) NOT NULL,
    account_key CHAR(64) NOT NULL,
    PRIMARY KEY (member, account_key),
    FOREIGN KEY (member) REFERENCES owners(slot)
) ENGINE=InnoDB;
GRANT SELECT, INSERT, DELETE ON jhub.team_access TO 'jhub_app'@'%';
