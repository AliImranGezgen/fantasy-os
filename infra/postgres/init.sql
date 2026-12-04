-- Runs only when initializing an empty PostgreSQL data volume, as bootstrap admin.
-- Use URL-safe generated hex passwords in environment files.
\getenv app_password FANTASY_DB_PASSWORD
SELECT format('CREATE ROLE fantasy LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD %L', :'app_password') \gexec
CREATE EXTENSION IF NOT EXISTS vector;
CREATE SCHEMA app AUTHORIZATION fantasy;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT CONNECT ON DATABASE fantasy TO fantasy;
GRANT USAGE ON SCHEMA public TO fantasy;
ALTER ROLE fantasy IN DATABASE fantasy SET search_path = app, public;
