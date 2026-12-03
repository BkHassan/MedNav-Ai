-- MedNav AI: MySQL 8 schema. Run it on an empty database (see setup_dev.sql).
-- Every DATETIME is in UTC. Public identifiers are derived from the integer
-- keys: users.id 4 is USR-004, missions.id 1 is MIS-0001.
-- Stock quantities are kept in Fuseki only.

CREATE TABLE users (
  id            INT UNSIGNED NOT NULL AUTO_INCREMENT,
  username      VARCHAR(64)  NOT NULL,
  full_name     VARCHAR(120) NOT NULL,
  password_hash VARCHAR(255) NOT NULL,
  role          ENUM('STANDARD', 'MAJEURE') NOT NULL,
  active        BOOLEAN      NOT NULL DEFAULT TRUE,
  created_at    DATETIME(6)  NOT NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_users_username (username)
) ENGINE = InnoDB;

-- The browser holds a random token; only its SHA-256 is stored here.
CREATE TABLE user_sessions (
  token_hash CHAR(64)     NOT NULL,
  user_id    INT UNSIGNED NOT NULL,
  created_at DATETIME(6)  NOT NULL,
  expires_at DATETIME(6)  NOT NULL,
  PRIMARY KEY (token_hash),
  KEY ix_user_sessions_user (user_id),
  CONSTRAINT fk_user_sessions_user FOREIGN KEY (user_id) REFERENCES users (id)
) ENGINE = InnoDB;

CREATE TABLE missions (
  id                INT UNSIGNED NOT NULL AUTO_INCREMENT,
  requested_by      INT UNSIGNED NOT NULL,
  command_text      TEXT         NOT NULL,
  -- Optional, sent by React: the same key never creates a second mission
  idempotency_key   VARCHAR(64)  CHARACTER SET ascii COLLATE ascii_bin NULL,
  status            ENUM('CREATED', 'INTERPRETING', 'VALIDATING', 'QUEUED',
                         'TO_PICKUP', 'PICKING_UP', 'TO_DESTINATION',
                         'DELIVERING', 'RETURNING', 'COMPLETED',
                         'REJECTED', 'FAILED', 'INTERRUPTED') NOT NULL,
  reason_code       VARCHAR(64)  NULL,
  -- Words extracted by the LLM
  item_query        VARCHAR(255) NULL,
  destination_query VARCHAR(255) NULL,
  -- Identifiers verified by the semantic service
  item_id           VARCHAR(255) NULL,
  pickup_zone_id    VARCHAR(64)  NULL,
  dropoff_zone_id   VARCHAR(64)  NULL,
  -- Can be true before the return to base
  delivered         BOOLEAN      NOT NULL DEFAULT FALSE,
  created_at        DATETIME(6)  NOT NULL,
  queued_at         DATETIME(6)  NULL,
  started_at        DATETIME(6)  NULL,
  finished_at       DATETIME(6)  NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_missions_idempotency (requested_by, idempotency_key),
  KEY ix_missions_queue (status, queued_at),
  CONSTRAINT fk_missions_requested_by FOREIGN KEY (requested_by) REFERENCES users (id)
) ENGINE = InnoDB;

CREATE TABLE mission_steps (
  id          INT UNSIGNED NOT NULL AUTO_INCREMENT,
  mission_id  INT UNSIGNED NOT NULL,
  step_id     VARCHAR(16)  NOT NULL,
  step_order  SMALLINT UNSIGNED NOT NULL,
  type        VARCHAR(32)  NOT NULL,
  zone_id     VARCHAR(64)  NOT NULL,
  -- Pose sent to the robot, in the map frame. NULL for virtual load and unload
  x           DOUBLE       NULL,
  y           DOUBLE       NULL,
  yaw         DOUBLE       NULL,
  -- Status of the step itself, virtual ones included. NULL means not started
  status      ENUM('RUNNING', 'SUCCEEDED', 'FAILED', 'CANCELED') NULL,
  -- Last state given by the ROS Bridge (contract D). NULL for virtual steps
  navigation_status ENUM('ACCEPTED', 'RUNNING', 'SUCCEEDED', 'FAILED', 'CANCELED') NULL,
  -- Command identifier returned by the ROS Bridge
  goal_id     VARCHAR(64)  NULL,
  started_at  DATETIME(6)  NULL,
  finished_at DATETIME(6)  NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_mission_steps_step_id (mission_id, step_id),
  UNIQUE KEY uq_mission_steps_order (mission_id, step_order),
  CONSTRAINT fk_mission_steps_mission FOREIGN KEY (mission_id) REFERENCES missions (id),
  CONSTRAINT ck_mission_steps_pose CHECK (
    (x IS NULL AND y IS NULL AND yaw IS NULL)
    OR (x IS NOT NULL AND y IS NOT NULL AND yaw IS NOT NULL)
  )
) ENGINE = InnoDB;

-- Append-only: the application account may only SELECT and INSERT here.
CREATE TABLE mission_events (
  id          BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  mission_id  INT UNSIGNED NOT NULL,
  type        VARCHAR(32)  NOT NULL,
  -- Who caused it: a user (USR-004), a service (LLM, ROS_BRIDGE...), WORKER or OPERATOR
  source      VARCHAR(16)  NOT NULL,
  from_status ENUM('CREATED', 'INTERPRETING', 'VALIDATING', 'QUEUED',
                   'TO_PICKUP', 'PICKING_UP', 'TO_DESTINATION',
                   'DELIVERING', 'RETURNING', 'COMPLETED',
                   'REJECTED', 'FAILED', 'INTERRUPTED') NULL,
  to_status   ENUM('CREATED', 'INTERPRETING', 'VALIDATING', 'QUEUED',
                   'TO_PICKUP', 'PICKING_UP', 'TO_DESTINATION',
                   'DELIVERING', 'RETURNING', 'COMPLETED',
                   'REJECTED', 'FAILED', 'INTERRUPTED') NULL,
  reason_code VARCHAR(64)  NULL,
  step_id     VARCHAR(16)  NULL,
  message     TEXT         NULL,
  created_at  DATETIME(6)  NOT NULL,
  PRIMARY KEY (id),
  KEY ix_mission_events_mission (mission_id, id),
  CONSTRAINT fk_mission_events_mission FOREIGN KEY (mission_id) REFERENCES missions (id)
) ENGINE = InnoDB;
