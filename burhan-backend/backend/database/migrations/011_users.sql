-- Accounts for the mobile app. Every document belongs to a user; the app must log in to use the API.

CREATE TABLE IF NOT EXISTS users (
    id             text PRIMARY KEY,                  -- random id made by the API
    name           text NOT NULL,
    email          text NOT NULL,                     -- stored as typed; unique without regard to case
    password_hash  text NOT NULL,                     -- scrypt, see backend/services/auth.py (never the password)
    created_at     timestamptz NOT NULL DEFAULT now(),
    last_login_at  timestamptz
);
CREATE UNIQUE INDEX IF NOT EXISTS users_email_idx ON users (lower(email));

-- One row per logged-in phone. Only a SHA-256 of the token is stored, so a database copy cannot be used to log in.
CREATE TABLE IF NOT EXISTS user_sessions (
    token_hash    text PRIMARY KEY,
    user_id       text NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    device_id     text,
    created_at    timestamptz NOT NULL DEFAULT now(),
    last_used_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS user_sessions_user_idx ON user_sessions (user_id);

-- Documents made before accounts existed have no user yet; the first account to log in on that phone gets them.
ALTER TABLE user_documents ADD COLUMN IF NOT EXISTS user_id text REFERENCES users(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS user_documents_user_idx ON user_documents (user_id, created_at DESC);
