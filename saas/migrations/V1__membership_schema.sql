-- MySQL 8.4. UTC Unix timestamps in seconds; monetary amounts in CNY cents.
-- Binary, NO PAD comparisons keep opaque identifiers and login names exact.
CREATE TABLE portal_state (
    id TINYINT PRIMARY KEY CHECK (id = 1),
    instance_id CHAR(36) NOT NULL,
    initialized BOOLEAN NOT NULL DEFAULT FALSE,
    otp BINARY(32)
) ENGINE=InnoDB;

CREATE TABLE plans (
    code VARCHAR(16) PRIMARY KEY,
    name VARCHAR(40) NOT NULL,
    cents INT UNSIGNED NOT NULL,
    accounts INT UNSIGNED NOT NULL,
    gib INT UNSIGNED NOT NULL,
    ai INT UNSIGNED NOT NULL,
    position TINYINT UNSIGNED NOT NULL UNIQUE
) ENGINE=InnoDB;

CREATE TABLE owners (
    slot VARCHAR(64) PRIMARY KEY,
    seq BIGINT UNSIGNED NOT NULL AUTO_INCREMENT UNIQUE,
    login VARCHAR(80) NOT NULL UNIQUE,
    label VARCHAR(96) NOT NULL,
    email VARCHAR(80) UNIQUE,
    salt BINARY(16),
    verifier BINARY(64),
    temporary BOOLEAN NOT NULL DEFAULT TRUE,
    active BOOLEAN NOT NULL DEFAULT TRUE,
    failures INT UNSIGNED NOT NULL DEFAULT 0,
    locked_until BIGINT NOT NULL DEFAULT 0,
    otp_step BIGINT NOT NULL DEFAULT -1,
    workspace VARCHAR(63) UNIQUE,
    binding CHAR(64) NOT NULL UNIQUE,
    plan VARCHAR(16) NOT NULL DEFAULT 'free',
    valid_until BIGINT NOT NULL DEFAULT 0,
    gift_plan VARCHAR(16),
    gift_until BIGINT NOT NULL DEFAULT 0,
    FOREIGN KEY (plan) REFERENCES plans(code),
    FOREIGN KEY (gift_plan) REFERENCES plans(code),
    INDEX waitlist (active, workspace, seq)
) ENGINE=InnoDB;

CREATE TABLE sessions (
    digest BINARY(32) PRIMARY KEY,
    slot VARCHAR(64) NOT NULL,
    expires BIGINT NOT NULL,
    FOREIGN KEY (slot) REFERENCES owners(slot),
    INDEX session_expiry (expires)
) ENGINE=InnoDB;

CREATE TABLE audit (
    id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    created BIGINT NOT NULL,
    actor VARCHAR(80) NOT NULL,
    action VARCHAR(128) NOT NULL,
    target VARCHAR(128) NOT NULL,
    detail TEXT NOT NULL
) ENGINE=InnoDB;

CREATE TABLE invites (
    id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    digest BINARY(32) NOT NULL UNIQUE,
    created BIGINT NOT NULL,
    expires BIGINT NOT NULL,
    used_by VARCHAR(64),
    revoked BOOLEAN NOT NULL DEFAULT FALSE,
    FOREIGN KEY (used_by) REFERENCES owners(slot)
) ENGINE=InnoDB;

CREATE TABLE mail_codes (
    email VARCHAR(80) NOT NULL,
    purpose VARCHAR(16) NOT NULL,
    slot VARCHAR(64) NOT NULL,
    digest BINARY(32) NOT NULL,
    expires BIGINT NOT NULL,
    PRIMARY KEY (email, purpose),
    INDEX mail_expiry (expires),
    INDEX mail_owner (slot)
) ENGINE=InnoDB;

CREATE TABLE mail_requests (
    id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    address BINARY(32) NOT NULL,
    created BIGINT NOT NULL,
    INDEX recent_mail (address, created),
    INDEX mail_window (created)
) ENGINE=InnoDB;

CREATE TABLE orders (
    id VARCHAR(64) PRIMARY KEY,
    seq BIGINT UNSIGNED NOT NULL AUTO_INCREMENT UNIQUE,
    slot VARCHAR(64) NOT NULL,
    plan VARCHAR(16) NOT NULL,
    cents INT UNSIGNED NOT NULL CHECK (cents > 0),
    channel VARCHAR(16) NOT NULL,
    created BIGINT NOT NULL,
    status VARCHAR(16) NOT NULL DEFAULT 'pending',
    checkout VARCHAR(255) UNIQUE,
    checkout_url TEXT,
    reference VARCHAR(255) UNIQUE,
    paid BIGINT,
    ends BIGINT,
    refunded INT UNSIGNED NOT NULL DEFAULT 0,
    refund_ref VARCHAR(255) UNIQUE,
    instructions TEXT NOT NULL,
    -- MySQL unique indexes permit many NULLs, but only one open order per owner.
    pending_slot VARCHAR(64) GENERATED ALWAYS AS (IF(status='pending',slot,NULL)) STORED UNIQUE,
    CHECK (refunded <= cents),
    FOREIGN KEY (slot) REFERENCES owners(slot),
    FOREIGN KEY (plan) REFERENCES plans(code),
    INDEX order_history (slot, created, seq),
    INDEX order_expiry (status, created)
) ENGINE=InnoDB;

CREATE TABLE payment_events (
    event_id VARCHAR(255) PRIMARY KEY,
    received BIGINT NOT NULL,
    order_id VARCHAR(64) NOT NULL,
    FOREIGN KEY (order_id) REFERENCES orders(id)
) ENGINE=InnoDB;

CREATE TABLE ai_usage (
    slot VARCHAR(64) NOT NULL,
    month CHAR(7) NOT NULL,
    ai BIGINT UNSIGNED NOT NULL DEFAULT 0,
    PRIMARY KEY (slot, month),
    FOREIGN KEY (slot) REFERENCES owners(slot)
) ENGINE=InnoDB;
