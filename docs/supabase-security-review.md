# Supabase security review (Task 15)

**Status (15 December 2026): migration `0003` has been applied to the hosted database by the developer
(`0001` to `0003`), and the post-migration metadata checks passed (section 20). Task 15's acceptance
criteria are met at the metadata level, as developer-reported evidence. An actual restricted-role Data API
request, the hosted schema constraints, and several dashboard fields were NOT verified and are listed in
section 20.4.** The agent did not run any hosted check.

**Phase 3 (15 December 2026): migration `0004` (the `incidents` table) has also been applied by the developer.
Section 21 records the evidence and its limits.**
- Sections 1 to 14 are the review procedure prepared in Task 15.1. The agent did not connect to
  Supabase or run any SQL in it, and did not read `.env`.
- **Section 16 records the evidence the developer reported** after running the review. The agent did not
  independently execute those checks. Statuses there say "developer-reported".
- **Section 17 describes migration `0003`** and what was and was not verified locally.
- **Section 18 holds the read-only queries to run after the hosted migration.**
- The queries in sections 4 and 11 have been run by the developer (per the report) but never by the agent.
  If a query returns a syntax error, send back the error text and the query number and nothing else.

Related: [`supabase-verification.md`](supabase-verification.md) (the Session Pooler run, which did **not** check
the Data API or Row Level Security), [`database-setup.md`](database-setup.md), requirement PV-15 and design
section 15 in `.kiro/specs/contextual-payment-verification/`.

## 1. What this review answers

Before Phase 2 data (confirmations and assessment snapshots, with amounts and recipient names) is stored on
Supabase, you need to know:

1. Can anyone reach `analysis_records` (Phase 1) or the new tables over the Supabase **Data API** with the
   public `anon` key or a signed-in user's token?
2. Which database role does the FastAPI backend really use, and does it have exactly the access it needs?
3. Will the new tables created by migration `0002` inherit grants you did not intend?
4. Is a further migration (`0003`) needed, or can the problem be solved by a dashboard setting or a manual,
   targeted change?

Intended architecture:

```
Next.js frontend -> FastAPI backend -> Supabase Session Pooler -> PostgreSQL
```

The frontend never talks to the database. No Supabase client library (`@supabase/supabase-js`, `createClient`)
is used anywhere in this repository (checked by text search of the repository, excluding `.env` files). Whether
**other** applications or tools use the same Supabase project is unknown to this repository. You must answer
that before disabling anything project-wide (section 6).

### Expected hosted state (an expectation, not a fact)

| Object | Expected now (before `0002`) | Expected after `0002` |
|---|---|---|
| Alembic revision | `0001` (recorded on 14 December 2026) | `0003` (the hosted upgrade goes `0001` to `0003` in one step) |
| `public.alembic_version` | exists | exists |
| `public.analysis_records` | exists. RLS is not set by migration `0001` (the hosted evidence in section 16 shows it **is** enabled there) | RLS enabled and client privileges revoked by `0003` |
| `public.payment_confirmations` | **does not exist** | exists, RLS enabled, no policies, no client privileges |
| `public.payment_assessments` | **does not exist** | exists, RLS enabled, no policies, no client privileges |

Do not assume this matches reality. Query A3 and A4 establish the actual state. A missing Phase 2 table
before `0002` is **expected and is not a finding**.

What the code does, from the migrations (read, not run):

- `0001` creates `analysis_records` and its index. It contains **no** `GRANT`, `REVOKE` or
  `ENABLE ROW LEVEL SECURITY`. Whatever access `analysis_records` has comes from Supabase's defaults.
- `0002` creates the two payment tables and runs `ALTER TABLE ... ENABLE ROW LEVEL SECURITY` on them, with no
  policies. It contains **no** `GRANT`, `REVOKE` or `FORCE ROW LEVEL SECURITY`. It does not change default
  privileges. The new tables therefore receive whatever default privileges the creating role has (A10). The
  developer's review confirmed those defaults grant every table privilege to `anon` and `authenticated`.
- `0003` (new) closes that gap for the three application tables (section 17).

## 2. Roles: who is who

Do not assume the SQL Editor and the application use the same role.

| Actor | Typically | Notes |
|---|---|---|
| **SQL Editor** | the `postgres` role (confirm with A1) | Runs your pasted SQL with that role's rights. What it can see says nothing about what the backend can do. |
| **FastAPI backend** | the login in your `DATABASE_URL`, e.g. `postgres.<project-ref>` through the Session Pooler | The pooler maps this login to a database role (often also `postgres`). Establish it with the diagnostic in section 5, never from memory. |
| **Alembic** | the same `DATABASE_URL` as the backend, unless you override it | It creates the tables, so that role becomes the owner and its default privileges apply. |
| **`anon`** | the Data API role for requests that carry only the public (publishable/anon) key | Not used by this application. It should have no access to application tables. |
| **`authenticated`** | the Data API role for signed-in Supabase Auth users | Not used by this application. It should have no access to application tables. |
| **`service_role`** | the Data API role used with a secret (service) key. Has `BYPASSRLS` | Never in a browser. Do not share its key. Not used by this application. |
| **Table owner** | the role that ran `CREATE TABLE` | An owner is **not** subject to Row Level Security unless `FORCE ROW LEVEL SECURITY` is set. |
| **`BYPASSRLS` roles** | `service_role` and (on Supabase) normally `postgres`; check with A2 | They ignore all RLS policies. |

Consequences that matter here:

- RLS on a table only restricts roles that are neither the owner nor `BYPASSRLS`. If the backend connects as
  the owner (or a `BYPASSRLS` role), enabling RLS does **not** break the backend, and also gives the backend no
  protection. RLS here exists to protect against the **Data API roles**.
- Grants and RLS are two separate layers. Grants decide whether a role can touch a table at all. RLS decides
  which rows. Supabase documents using both for anything exposed. **RLS enabled alone does not prove the
  configuration is appropriate.** `TRUNCATE`, `REFERENCES` and `TRIGGER` privileges are not governed by row
  policies, so leftover grants on these are still worth removing.
- Supabase documents that, on existing projects, new tables in `public` receive all privileges for `anon`,
  `authenticated` and `service_role` by default, and that this can differ per project (platform defaults are
  being changed). Existing tables keep their grants. Your project's real defaults come from A10.

## 3. How to run the queries

1. Use the SQL Editor of **the project you intend to deploy to**. Confirm the project name and reference in the
   dashboard first (section 8).
2. Run **one query at a time**. The editor shows only the last result of a multi-statement script.
3. Every query only reads catalogue metadata (`pg_class`, `pg_roles`, `pg_policies`, ...). **None selects rows
   from `analysis_records` or any payment table** (no results, amounts, recipients or session keys). Query A3 reads
   only the one-row `alembic_version` table (the revision string).
4. Paste each result into the table in section 9, or copy it as text. Section 10 says what to remove first.
5. Tables that do not exist yet return `MISSING` / `TABLE_MISSING` rows instead of an error. A role that does
   not exist returns `ROLE_MISSING`.

## 4. Stage A: queries to run **before** migration 0002

### A1. Who the SQL Editor is

```sql
select current_user                           as sql_editor_role,
       session_user                           as session_role,
       current_database()                     as database_name,
       current_setting('server_version')      as server_version,
       (select rolbypassrls from pg_roles where rolname = current_user) as role_bypasses_rls,
       (select rolsuper     from pg_roles where rolname = current_user) as role_is_superuser;
```

- **Purpose:** know which role your later results are about.
- **Expect:** `sql_editor_role` is `postgres`; `database_name` is `postgres`.
- **Also acceptable:** another role. Then every other result is about that role.
- **Concern:** `database_name` is not the database you intend to migrate.
- **Blocks:** nothing by itself. Wrong database or project blocks migration until resolved.

### A2. Roles and their attributes

```sql
select r.rolname,
       r.rolcanlogin  as can_login,
       r.rolinherit   as inherits_privileges,
       r.rolbypassrls as bypasses_rls,
       r.rolsuper     as superuser,
       r.rolcreaterole as can_create_roles,
       coalesce((select string_agg(pg_get_userbyid(m.roleid)::text, ', ' order by pg_get_userbyid(m.roleid)::text)
                 from pg_auth_members m
                 where m.member = r.oid), '') as member_of
from pg_roles r
where r.rolname in ('anon', 'authenticated', 'service_role', 'authenticator', 'postgres', 'supabase_admin')
   or r.rolname = current_user
order by r.rolname;
```

- **Purpose:** confirm the Data API roles are what they should be (section 2).
- **Expect:** `anon` and `authenticated`: `can_login = false`, `bypasses_rls = false`. `service_role`:
  `bypasses_rls = true`. `authenticator`: `can_login = true`, `inherits_privileges = false`, `member_of`
  includes `anon`, `authenticated`, `service_role`. `postgres`: `bypasses_rls = true`.
- **Also acceptable:** a role that is absent from the result (it simply does not exist in this project).
- **Concern:** `anon` or `authenticated` with `bypasses_rls = true` or `can_login = true`.
  That is **BLOCKED** until explained.
- **Blocks:** concern above blocks live use. Not the migration itself.

### A3. Alembic revision

```sql
select case
         when to_regclass('public.alembic_version') is null
           then 'MISSING: public.alembic_version'
         else query_to_xml('select version_num from public.alembic_version', true, true, '')::text
       end as alembic_revision;
```

- **Purpose:** the hosted revision. This is the only query that reads a table's contents (one revision string).
- **Expect:** text containing `0001`.
- **Also acceptable:** `0002` (then Stage A is already partly Stage B: say so), or `MISSING` (the database was
  never migrated, which contradicts `supabase-verification.md`: stop and find out why).
- **Concern:** any other value, or several `<row>` entries.
- **Blocks:** a revision other than `0001` or `0002` blocks migration until understood.
- **Further check:** `uv run alembic current` from your machine (section 8) must agree.

### A4. Do the application tables exist (and are they tables)?

```sql
with expected(relname, purpose) as (
  values ('analysis_records',      'Phase 1 table'),
         ('alembic_version',       'Alembic bookkeeping'),
         ('payment_confirmations', 'Phase 2 table (exists only after 0002)'),
         ('payment_assessments',   'Phase 2 table (exists only after 0002)')
)
select e.relname,
       e.purpose,
       case when c.oid is null then 'MISSING' else 'EXISTS' end as status,
       case c.relkind when 'r' then 'table' when 'p' then 'partitioned table'
                      when 'v' then 'VIEW'  when 'm' then 'MATERIALIZED VIEW'
                      when 'f' then 'foreign table' else c.relkind::text end as kind
from expected e
left join pg_class c
       on c.relname = e.relname
      and c.relnamespace = 'public'::regnamespace
      and c.relkind in ('r', 'p', 'v', 'm', 'f')
order by e.relname;
```

- **Expect (Stage A):** `analysis_records` and `alembic_version` `EXISTS` as `table`. The two payment tables
  `MISSING`.
- **Also acceptable:** the payment tables `EXISTS` if `0002` was already applied (then A3 shows `0002`).
- **Concern:** an application name that is a `VIEW`, or `analysis_records` missing.
- **Blocks:** missing `analysis_records` blocks (state does not match the records). Missing payment tables
  does **not** block and is **not** a finding.

### A4b. The same names in other schemas

```sql
select n.nspname as schema_name, c.relname, c.relkind::text as kind
from pg_class c
join pg_namespace n on n.oid = c.relnamespace
where c.relname in ('analysis_records', 'alembic_version', 'payment_confirmations', 'payment_assessments')
  and n.nspname <> 'public'
order by 1, 2;
```

- **Expect:** no rows. **Concern:** a copy in another schema (it may have different grants or exposure).
  `REVIEW`.

### A5. Ownership, RLS and FORCE RLS

```sql
with expected(relname) as (
  values ('analysis_records'), ('alembic_version'), ('payment_confirmations'), ('payment_assessments')
)
select e.relname,
       case when c.oid is null then 'MISSING' else 'EXISTS' end as status,
       pg_get_userbyid(c.relowner) as owner,
       c.relrowsecurity            as rls_enabled,
       c.relforcerowsecurity       as rls_forced,
       r.rolbypassrls              as owner_bypasses_rls,
       r.rolsuper                  as owner_is_superuser
from expected e
left join pg_class c
       on c.relname = e.relname
      and c.relnamespace = 'public'::regnamespace
      and c.relkind in ('r', 'p')
left join pg_roles r on r.oid = c.relowner
order by e.relname;
```

- **Purpose:** ownership and RLS state of each table.
- **Expect (Stage A):** `analysis_records` and `alembic_version`: owner `postgres` (or your migration role),
  `rls_enabled = false` (the application never enabled it), `rls_forced = false`.
  **`rls_enabled = false` on `analysis_records` is not itself a failure.** It is a risk only if A7/A8/A12/section 6
  show that `anon`, `authenticated` or `PUBLIC` can reach the table.
- **Also acceptable:** `rls_enabled = true` (someone enabled it; then check A6 for policies).
- **Concern:** `rls_forced = true` (then even the owner is subject to policies, and a backend with no policy
  would see no rows). A different owner than your backend role needs an explanation (A14).
- **Blocks:** nothing by itself. Combine with A8.

### A6. Policies on the application tables

```sql
with expected(relname) as (
  values ('analysis_records'), ('alembic_version'), ('payment_confirmations'), ('payment_assessments')
)
select e.relname,
       count(p.policyname) as policy_count,
       coalesce(string_agg(p.policyname || ' [' || p.cmd || '; roles=' || array_to_string(p.roles, ',') || ']',
                           ' | ' order by p.policyname), '(none)') as policies
from expected e
left join pg_policies p
       on p.schemaname = 'public'
      and p.tablename = e.relname
group by e.relname
order by e.relname;
```

- **Expect:** `policy_count = 0` for all four. The application defines no policies.
- **Also acceptable:** policies you created for another purpose. Read them: a policy `to anon` or `to public`
  with `using (true)` exposes every row the role's grants reach.
- **Concern:** any policy naming `anon`, `authenticated` or `public` on an application table: `REVIEW`.
- **Blocks:** a permissive policy for `anon`/`authenticated` on `analysis_records` blocks live use.

### A7. Table privileges as granted (including PUBLIC)

```sql
with acl as (
  select c.relname, a.grantee, a.privilege_type, a.is_grantable
  from pg_class c
  cross join lateral aclexplode(coalesce(c.relacl, acldefault('r', c.relowner))) as a
  where c.relnamespace = 'public'::regnamespace
    and c.relkind in ('r', 'p')
    and c.relname in ('analysis_records', 'alembic_version', 'payment_confirmations', 'payment_assessments')
)
select relname,
       case when grantee = 0 then 'PUBLIC' else pg_get_userbyid(grantee)::text end as grantee,
       string_agg(privilege_type, ', ' order by privilege_type) as privileges,
       bool_or(is_grantable) as can_regrant
from acl
group by relname, case when grantee = 0 then 'PUBLIC' else pg_get_userbyid(grantee)::text end
order by relname, grantee;
```

- **Purpose:** the explicit access list (the same list `\dp` shows). Rows only appear for existing tables.
- **Expect (safest):** only the owner (for example `postgres`), possibly `service_role` and nothing for
  `anon`, `authenticated` or `PUBLIC`.
- **Also acceptable:** `anon` and `authenticated` hold privileges **and** the Data API is disabled for the
  whole project, or `public` is not an exposed schema (section 6). Record both facts.
- **Concern:** any privilege for `anon`, `authenticated` or `PUBLIC` on `analysis_records` while RLS is off.
  This means the Data API could return every row to anyone holding the project's public key: **BLOCKED for live
  use and public deployment** until fixed (section 9 lists the options). It does **not** by itself prevent
  running migration `0002`, but fix it first if you can: the new tables will have the same default exposure.
- **Not applicable:** a table that does not exist has no rows.

### A8. Effective privileges (including inheritance and PUBLIC)

```sql
with expected(relname) as (
  values ('analysis_records'), ('alembic_version'), ('payment_confirmations'), ('payment_assessments')
),
client_roles(rolname) as (
  values ('anon'), ('authenticated'), ('service_role'), ('authenticator')
),
privs(priv) as (
  values ('SELECT'), ('INSERT'), ('UPDATE'), ('DELETE'), ('TRUNCATE'), ('REFERENCES'), ('TRIGGER')
)
select e.relname,
       cr.rolname,
       case
         when c.oid is null  then 'TABLE_MISSING'
         when ro.oid is null then 'ROLE_MISSING'
         else coalesce((select string_agg(p.priv, ', ' order by p.priv)
                        from privs p
                        where has_table_privilege(ro.oid, c.oid, p.priv)), '(none)')
       end as effective_privileges
from expected e
cross join client_roles cr
left join pg_class c
       on c.relname = e.relname
      and c.relnamespace = 'public'::regnamespace
      and c.relkind in ('r', 'p')
left join pg_roles ro on ro.rolname = cr.rolname
order by e.relname, cr.rolname;
```

- **Purpose:** what each Data API role can really do (Postgres' own answer, which includes role membership
  and `PUBLIC`). It does not consider RLS.
- **Expect:** `anon` and `authenticated`: `(none)` on every existing application table. `service_role` may
  show everything (it is a server-side role; keep its key off the client). `authenticator` shows `(none)`
  because it does not inherit.
- **Also acceptable:** privileges present but the Data API disabled or `public` unexposed (record the evidence).
- **Concern:** anything other than `(none)` for `anon` or `authenticated`. On a table with RLS off it means
  open reads or writes through the API: **BLOCKED** for live use. On a table with RLS on and no policy, rows
  are hidden but `TRUNCATE`, `REFERENCES` and `TRIGGER` stay granted: `REVIEW`.

### A9. Schema access

```sql
select r.rolname,
       case when ro.oid is null then 'ROLE_MISSING'
            else 'usage=' || has_schema_privilege(ro.oid, 'public', 'USAGE')::text
              || ', create=' || has_schema_privilege(ro.oid, 'public', 'CREATE')::text
       end as public_schema_access
from (values ('anon'), ('authenticated'), ('service_role'), ('authenticator'), ('postgres')) as r(rolname)
left join pg_roles ro on ro.rolname = r.rolname
union all
select 'current_user: ' || current_user::text,
       'usage=' || has_schema_privilege(current_user, 'public', 'USAGE')::text
         || ', create=' || has_schema_privilege(current_user, 'public', 'CREATE')::text
order by 1;
```

- **Expect:** `anon` and `authenticated` have `usage=true, create=false`. (`usage` is normal on Supabase: the
  Data API needs it. It does not grant table access.) `postgres` has both.
- **Concern:** `create=true` for `anon` or `authenticated`: `REVIEW` (they could create objects).
- **Backend need:** the migration role needs `create=true` (to create tables) and the backend role needs
  `usage=true`. Check the backend role with A14.

### A9b. Schema owner and ACL

```sql
select n.nspname as schema_name,
       pg_get_userbyid(n.nspowner) as owner,
       n.nspacl::text as schema_acl
from pg_namespace n
where n.nspname = 'public';
```

- **Expect:** owner is a Supabase-managed role (often `postgres`); the ACL lists `anon`, `authenticated`,
  `service_role` with `U` (usage). **Concern:** `C` (create) for `anon`, `authenticated` or `=` (PUBLIC).

### A10. Default privileges (affects tables migration 0002 will create)

```sql
with acl as (
  select d.defaclrole, d.defaclnamespace, d.defaclobjtype, a.grantee, a.privilege_type
  from pg_default_acl d
  cross join lateral aclexplode(d.defaclacl) as a
)
select pg_get_userbyid(acl.defaclrole) as when_created_by,
       coalesce(n.nspname, '(all schemas)') as in_schema,
       case acl.defaclobjtype when 'r' then 'tables' when 'S' then 'sequences'
                              when 'f' then 'functions' when 'T' then 'types'
                              when 'n' then 'schemas' else acl.defaclobjtype::text end as object_type,
       case when acl.grantee = 0 then 'PUBLIC' else pg_get_userbyid(acl.grantee)::text end as granted_to,
       string_agg(acl.privilege_type, ', ' order by acl.privilege_type) as privileges
from acl
left join pg_namespace n on n.oid = acl.defaclnamespace
group by 1, 2, 3, 4
order by 1, 2, 3, 4;
```

- **Purpose:** which privileges a **new** table receives automatically. Only rows where `when_created_by` is
  the role that runs Alembic (section 5 tells you which) and `object_type` is `tables` matter for `0002`.
- **Expect, best case:** no `tables` rows granting to `anon` or `authenticated` for the migration role. Then
  `0002` creates tables with no Data API access. (The developer's evidence shows the opposite: see section 16.)
- **Also acceptable:** `postgres` / `public` / `tables` granting to `anon, authenticated, service_role`. This is
  Supabase's documented default for many projects. Then the new tables **will** inherit grants after `0002`
  (RLS on, no policies, so rows are hidden, but the grants exist). Plan the manual revoke or `0003` (section 9).
- **Concern:** `PUBLIC` granted on tables or schemas.
- **Blocks:** does not block migration. It decides whether Stage B will show unwanted grants.
- Changing defaults (`ALTER DEFAULT PRIVILEGES`) affects every future table in the project, not just this
  application's. Do not change it before checking what else the project hosts.

### A11. Views that read the application tables (they can bypass RLS)

```sql
select schemaname as schema_name, viewname as name, 'view' as kind
from pg_views
where schemaname not in ('pg_catalog', 'information_schema')
  and (definition ilike '%analysis_records%'
    or definition ilike '%payment_confirmations%'
    or definition ilike '%payment_assessments%')
union all
select schemaname, matviewname, 'materialized view'
from pg_matviews
where schemaname not in ('pg_catalog', 'information_schema')
  and (definition ilike '%analysis_records%'
    or definition ilike '%payment_confirmations%'
    or definition ilike '%payment_assessments%')
order by 1, 2;
```

- **Expect:** no rows. This returns names only, never the view text.
- **Concern:** any row. Supabase documents that views are usually created by `postgres` and so bypass RLS.
  A readable view over these tables is exposure regardless of table RLS: `REVIEW`, possibly `BLOCKED`.

### A12. Realtime publications that include the tables

```sql
select pubname, schemaname, tablename
from pg_publication_tables
where tablename in ('analysis_records', 'alembic_version', 'payment_confirmations', 'payment_assessments')
order by 1, 2, 3;
```

- **Expect:** no rows. **Concern:** a row for `supabase_realtime` means table changes can be streamed to
  Realtime subscribers (subject to RLS/grants): `REVIEW`.

### A13. API settings stored on the roles (a supplement, not authoritative)

```sql
select r.rolname, cfg as setting
from pg_db_role_setting s
join pg_roles r on r.oid = s.setrole
cross join lateral unnest(s.setconfig) as cfg
where r.rolname in ('authenticator', 'anon', 'authenticated', 'service_role')
  and cfg like 'pgrst.%'
order by 1, 2;
```

- **Purpose:** some projects keep PostgREST settings (for example `pgrst.db_schemas`, the exposed schemas) on the
  `authenticator` role.
- **Expect:** either rows such as `pgrst.db_schemas=public,graphql_public`, or **no rows**. No rows is normal
  where the platform manages these settings outside the database. **No rows proves nothing about exposure.**
  The dashboard (section 6) is authoritative.
- **Concern:** `public` in `pgrst.db_schemas` is Supabase's usual default and only matters together with A7/A8.

### A14. Does a given role have the access the backend needs? (run after section 5)

Replace `REPLACE_WITH_BACKEND_ROLE` with the role name the diagnostic (section 5) printed as `backend_role`
(for example `postgres`). Leave nothing else unchanged.

```sql
with backend(rolname) as (
  values ('REPLACE_WITH_BACKEND_ROLE')
),
expected(relname) as (
  values ('analysis_records'), ('alembic_version'), ('payment_confirmations'), ('payment_assessments')
)
select b.rolname as backend_role,
       e.relname,
       case
         when ro.oid is null then 'ROLE_NOT_FOUND (did you replace the placeholder?)'
         when c.oid is null  then 'TABLE_MISSING'
         else concat('SELECT=',  has_table_privilege(ro.oid, c.oid, 'SELECT'),
                     ' INSERT=', has_table_privilege(ro.oid, c.oid, 'INSERT'),
                     ' UPDATE=', has_table_privilege(ro.oid, c.oid, 'UPDATE'),
                     ' DELETE=', has_table_privilege(ro.oid, c.oid, 'DELETE'),
                     ' owner_or_member=', pg_has_role(ro.oid, c.relowner, 'USAGE'),
                     ' bypasses_rls=', ro.rolbypassrls,
                     ' rls_enabled=', c.relrowsecurity,
                     ' schema_usage=', has_schema_privilege(ro.oid, 'public', 'USAGE'),
                     ' schema_create=', has_schema_privilege(ro.oid, 'public', 'CREATE'))
       end as access
from backend b
cross join expected e
left join pg_roles ro on ro.rolname = b.rolname
left join pg_class c
       on c.relname = e.relname
      and c.relnamespace = 'public'::regnamespace
      and c.relkind in ('r', 'p');
```

- **Purpose:** the application needs `SELECT`, `INSERT`, `UPDATE`, `DELETE` on the three data tables, the
  `purge-expired` command needs `DELETE`, Alembic needs `INSERT`/`UPDATE` on `alembic_version`, and the
  migration role needs `schema_create=true`.
- **Expect:** all four `true` on every existing table. Either `owner_or_member=true` or `bypasses_rls=true`,
  **or** `rls_enabled=false`. `schema_usage=true`.
- **Concern:** `rls_enabled=true`, `bypasses_rls=false` and `owner_or_member=false` on a table the backend
  uses means RLS would hide every row from the backend (it would need an explicit policy). That is a
  **BLOCKED** state for any plan that enables RLS on that table (section 9).

### A15. (Optional) Other tables in `public`

Only to judge the blast radius of a project-wide change. It lists table **names** in `public`, nothing else.
Skip it if you know the project holds only this application.

```sql
select c.relname as table_name,
       c.relrowsecurity as rls_enabled,
       coalesce((select string_agg(distinct pg_get_userbyid(a.grantee)::text, ', ')
                 from aclexplode(coalesce(c.relacl, acldefault('r', c.relowner))) as a
                 where a.grantee in (select oid from pg_roles where rolname in ('anon', 'authenticated'))), '') as client_role_grantees
from pg_class c
where c.relnamespace = 'public'::regnamespace
  and c.relkind in ('r', 'p')
  and c.relname not in ('analysis_records', 'alembic_version', 'payment_confirmations', 'payment_assessments')
order by c.relname;
```

- **Meaning:** tables that belong to something else and rely on `anon`/`authenticated` grants. If any exist,
  disabling the Data API or changing default privileges project-wide could break them. This application does
  not use them. Do not change them as part of this review.

## 5. Backend role diagnostic (developer-run, read-only, optional)

The SQL Editor shows the SQL Editor's role. The application connects through the Session Pooler with the
login in `DATABASE_URL`. This diagnostic tells you which role that really is and what it can do. It uses the
application's own settings loader and engine factory (`app.core.config.load_settings`,
`app.db.engine.build_engine`).

It is **a command to paste, not a file in the repository**, and the agent has not run it. What it does:

- Loads settings the way the application does (so it reads **your local** `backend/.env` and environment).
- **Before any connection**, prints the driver, host, port, database name and SSL mode, and refuses unless the
  driver is `postgresql+asyncpg`, the SSL mode is `require` and the host ends in `.pooler.supabase.com`.
  It never prints the URL, username or password.
- Opens one connection, starts a transaction and sets `SET TRANSACTION READ ONLY` first. It refuses to continue
  unless the server confirms `transaction_read_only = on`, so it cannot change anything. It then rolls back.
- Runs only catalogue queries (role attributes, role memberships, table ownership and privileges, TLS state).
  It selects **no** application data.
- On any failure it prints only the exception class name (driver messages can contain the user name).
- Always disposes the engine.

From `backend/` (setting the two variables avoids needing a Gemini key):

```bash
cd backend
AI_PROVIDER=mock PERSISTENCE_MODE=postgres uv run python - <<'PY'
import asyncio
import sys

from sqlalchemy import text

from app.core.config import ConfigurationError, load_settings
from app.db.engine import build_engine, database_url

EXPECTED_HOST_SUFFIX = ".pooler.supabase.com"  # edit only if your pooler host differs
TABLES = ("analysis_records", "alembic_version", "payment_confirmations", "payment_assessments")

try:
    settings = load_settings()
    url = database_url(settings)
except (ConfigurationError, ValueError) as exc:
    sys.exit(f"configuration problem: {exc}")

host = url.host or ""
print("driver  :", url.drivername)
print("host    :", host)
print("port    :", url.port)
print("database:", url.database)
print("ssl mode:", settings.db_ssl_mode)
if url.drivername != "postgresql+asyncpg":
    sys.exit("refused: the driver is not postgresql+asyncpg")
if settings.db_ssl_mode != "require":
    sys.exit("refused: DB_SSL_MODE is not 'require'")
if not host.endswith(EXPECTED_HOST_SUFFIX):
    sys.exit(f"refused: the host does not end with {EXPECTED_HOST_SUFFIX}")
if url.port != 5432:
    print("note: the Session Pooler normally uses port 5432")

SQL = {
    "role": "select current_user::text as backend_role, session_user::text as session_role, "
            "current_database()::text as database_name",
    "attributes": "select rolsuper as superuser, rolbypassrls as bypasses_rls, rolcanlogin as can_login, "
                  "rolinherit as inherits, rolcreaterole as can_create_roles "
                  "from pg_roles where rolname = current_user",
    "member_of": "select pg_get_userbyid(m.roleid)::text as member_of from pg_auth_members m "
                 "join pg_roles r on r.oid = m.member where r.rolname = current_user order by 1",
    "tls": "select ssl, version, cipher from pg_stat_ssl where pid = pg_backend_pid()",
    "schema": "select has_schema_privilege(current_user, 'public', 'USAGE') as schema_usage, "
              "has_schema_privilege(current_user, 'public', 'CREATE') as schema_create",
    "tables": "select c.relname::text as table_name, pg_get_userbyid(c.relowner)::text as owner, "
              "pg_has_role(current_user, c.relowner, 'USAGE') as is_owner_or_member, "
              "c.relrowsecurity as rls_enabled, c.relforcerowsecurity as rls_forced, "
              "has_table_privilege(current_user, c.oid, 'SELECT') as can_select, "
              "has_table_privilege(current_user, c.oid, 'INSERT') as can_insert, "
              "has_table_privilege(current_user, c.oid, 'UPDATE') as can_update, "
              "has_table_privilege(current_user, c.oid, 'DELETE') as can_delete "
              "from pg_class c where c.relnamespace = 'public'::regnamespace and c.relkind in ('r', 'p') "
              "and c.relname in ('analysis_records', 'alembic_version', "
              "'payment_confirmations', 'payment_assessments') order by c.relname",
}


async def main() -> None:
    engine = build_engine(settings, null_pool=True)
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SET TRANSACTION READ ONLY"))
            if (await conn.execute(text("SHOW transaction_read_only"))).scalar_one() != "on":
                sys.exit("refused: the read-only transaction could not be confirmed")
            print("read-only transaction: confirmed")
            found = []
            for name, statement in SQL.items():
                rows = (await conn.execute(text(statement))).mappings().all()
                print(f"\n== {name}")
                if not rows:
                    print("(no rows)")
                for row in rows:
                    print(dict(row))
                if name == "tables":
                    found = [row["table_name"] for row in rows]
            missing = [t for t in TABLES if t not in found]
            print("\ntables not present (expected for the payment tables before 0002):", missing or "none")
            await conn.rollback()
    finally:
        await engine.dispose()


try:
    asyncio.run(main())
except SystemExit:
    raise
except Exception as exc:  # the driver message can contain the user name: print the class only
    sys.exit(f"diagnostic failed: {type(exc).__name__}")
PY
```

How to read it:

| Output | Meaning |
|---|---|
| `backend_role` | The role the application really uses. Put it into A14. It is **not** guaranteed to equal the SQL Editor role (A1). |
| `bypasses_rls`, `superuser` | `true` means the backend ignores RLS (protection comes from grants and the Data API settings, not from RLS). |
| `member_of` | Roles it inherits from. Check it does not include `anon`, `authenticated` or `service_role`. |
| `tls` | `ssl = true` and a TLS version: the pooler connection is encrypted. (Certificate verification is not performed: see `supabase-verification.md`.) |
| `schema` | `schema_create = true` is needed by whichever role runs Alembic. |
| `tables` | Owner, whether the backend is owner or member of the owner, RLS flags, and `SELECT/INSERT/UPDATE/DELETE`. |

Share the output only after section 10's redaction (the host contains your region, which is not secret. The project reference should not appear
in this output because only role names and the pooler host are printed, but check before sharing).

Do not run it with `PERSISTENCE_MODE=memory`, and do not use `DATABASE_URL` for a database other than the one
you are reviewing.

## 6. Supabase dashboard review (developer, manual)

Dashboard layouts change. The names below come from Supabase documentation read on the day this document was
written. Where a label differs, record exactly what you see (a screenshot of the setting with the project
reference cropped out is fine) and do not guess.

Documentation used: *Securing your API* (grants, default privileges, "Disable the Data API"),
*Row Level Security* (grants and policies, bypassing RLS), *Using Custom Schemas* (exposed schemas). See
section 14.

| # | What to inspect | Where (per the docs; may differ) | What to record |
|---|---|---|---|
| D1 | **Is the Data API enabled?** | Project dashboard, Integrations, Data API, overview ("Enable Data API") | on or off |
| D2 | **Which schemas are exposed?** Is `public` in the list? | Data API settings, or Settings, API ("Exposed schemas") | the list of schemas |
| D3 | **"Automatically expose new tables"** (a setting that controls grants for new tables) | Data API settings | on or off. It changes default privileges for future tables only. Existing tables keep their grants. |
| D4 | **Does any other component use this project's Data API?** | Your own knowledge, other apps, scripts, dashboards, Edge Functions, anything using the project URL with an anon or publishable key | yes / no / unknown, and what |
| D5 | **API keys: which exist and who holds them** | Project settings, API keys | do not paste any key. Record only: is a secret/service key used anywhere other than a server you control? |
| D6 | **Database backups** | Database, Backups | plan, whether automatic backups exist and the latest backup time (section 8) |
| D7 | **Project identity** | Project settings, General | project name only (not the reference) and that it is the intended project |
| D8 | **Session Pooler settings** | Connect, Session pooler | pooler mode and port (5432). No password. |
| D9 | **Database advisors** (if present) | Database, Advisors / Security | any warnings naming `analysis_records`, "RLS disabled" or "exposed" (summary only) |

Interpretation:

- This application uses FastAPI for all data access. It does not need the Data API, so if D1 is on **and** D4
  is a confirmed "nothing else uses it", disabling the Data API removes the whole class of exposure
  (Supabase: with the Data API disabled "none of the auto-generated REST endpoints respond, regardless of
  grants or RLS"). **Do not disable it on the strength of this document alone.** If D4 is "yes" or "unknown",
  do not disable it. Use targeted grants instead (section 9).
- `public` in the exposed schemas (D2) is Supabase's usual default. It is a risk only if the tables are
  reachable by `anon` or `authenticated` (A7, A8).
- Turning D3 off protects **future** tables only. It does not repair `analysis_records`.
- **A good dashboard state (Data API off, or `public` not exposed) is a mitigation. It does not make
  `analysis_records` appropriately protected at the database layer.** If someone later enables the Data API,
  the database-layer grants decide the outcome. Record both layers.
- Never paste an API key or JWT into a chat, issue or this document.

## 7. Stage A decision table (template; the reported statuses are in section 16)

Status values: **PASS** (checked, as expected, with evidence), **REVIEW** (needs a human decision),
**BLOCKED** (must be fixed first), **NOT_APPLICABLE** (the object does not exist yet or the check does not
apply), **NOT_VERIFIED** (not yet checked).

| ID | Check | Where | Expected | Evidence you provide | Status | Blocks `0002`? | Blocks live use / public deployment? |
|---|---|---|---|---|---|---|---|
| A1 | SQL Editor role and database | SQL A1 | `postgres`, intended DB | role, database | NOT_VERIFIED | wrong DB: yes | no |
| A2 | Role attributes | SQL A2 | `anon`/`authenticated` no login, no bypass | the rows | NOT_VERIFIED | no | yes if abnormal |
| A3 | Alembic revision | SQL A3 | `0001` | the revision | NOT_VERIFIED | other than 0001/0002: yes | no |
| A4 | Tables exist | SQL A4, A4b | 2 existing, 2 missing | status column | NOT_VERIFIED | `analysis_records` missing: yes | no |
| A5 | Owner, RLS, FORCE | SQL A5 | owner, RLS off, not forced (Phase 1) | the rows | NOT_VERIFIED | no | with A8 |
| A6 | Policies | SQL A6 | none | counts | NOT_VERIFIED | no | permissive anon policy: yes |
| A7 | Granted privileges | SQL A7 | nothing for `anon`/`authenticated`/PUBLIC | grantee list | NOT_VERIFIED | no | any on `analysis_records` with RLS off: yes |
| A8 | Effective privileges | SQL A8 | `(none)` for `anon`/`authenticated` | the matrix | NOT_VERIFIED | no | as A7 |
| A9 | Schema access | SQL A9, A9b | usage only for client roles | the rows | NOT_VERIFIED | no | `create` for client roles: review |
| A10 | Default privileges | SQL A10 | none for client roles on tables | the rows | NOT_VERIFIED | no | decides Stage B |
| A11 | Views over the tables | SQL A11 | none | rows | NOT_VERIFIED | no | any readable view: yes |
| A12 | Realtime publication | SQL A12 | none | rows | NOT_VERIFIED | no | review |
| A13 | PostgREST role settings | SQL A13 | rows or none | rows | NOT_VERIFIED | no | supplement only |
| A14 | Backend role access | diagnostic + SQL A14 | all four true | both outputs | NOT_VERIFIED | no (but unknown role: yes) | yes if missing |
| D1 | Data API enabled | dashboard | recorded | on/off | NOT_VERIFIED | no | no |
| D2 | Exposed schemas | dashboard | recorded | list | NOT_VERIFIED | no | no |
| D3 | Auto-expose new tables | dashboard | recorded | on/off | NOT_VERIFIED | no | no |
| D4 | Other users of the Data API | you | recorded | yes/no/unknown | NOT_VERIFIED | no | decides remediation |
| D6 | Backups | dashboard | exists | plan, last backup | NOT_VERIFIED | **yes** (section 8) | no |
| B* | Stage B checks (section 11) | after `0002` | see section 11 | | NOT_APPLICABLE until `0002` runs | | |

An overall hosted verdict is only possible once A and D rows have evidence. A single `BLOCKED` row means:
fix, then re-run that query.

## 8. Backup and migration prerequisites (before the hosted upgrade; the target is now `0003`)

Nothing in this section was executed. **Update (15 December 2026): the hosted upgrade is one `alembic upgrade head`
from `0001` to `0003` (section 17.4), not `0002` alone. Section 17.8 adds the backup commands.** Complete every
line before running the migration yourself.

1. **Project.** In the dashboard confirm the project name and that it is the project for this application
   (D7). Confirm that your `DATABASE_URL` points to it without printing it: run the diagnostic (section 5) and
   compare the printed host and database with the dashboard's Session Pooler panel.
2. **Revision.** A3 and `uv run alembic current` both report `0001 (head)`.
3. **Backup or recovery plan.** Check D6. If automatic backups exist, note the most recent time. If they do
   not, take your own logical backup before migrating (for example `pg_dump` of the `public` schema over the
   connection details the dashboard gives you, with the password supplied through a secure prompt or
   `PGPASSWORD` for that one command and never written to a file). Or, because the data is synthetic and
   short-lived (24 hours), explicitly accept "recreate the data" as the recovery plan and write that decision
   down. Pick one and record it.
4. **Data preserved.** `0002` only creates two new tables and enables RLS on them. It does not touch
   `analysis_records`. Confirm this by reading `alembic/versions/0002_create_payment_tables.py` yourself.
5. **Downgrade implications.** `alembic downgrade 0001` drops `payment_assessments` and
   `payment_confirmations` **and all their rows**. `downgrade base` drops `analysis_records` as well. Neither is
   something to run on the hosted database without a backup. Local down/up has been tested on the disposable
   `kavach_test` database only.
6. **Connection target.** Alembic uses whatever `DATABASE_URL` is in your environment or `backend/.env`. Before
   running it, check the environment (`echo` only the host part, not the URL) and the diagnostic output.
   Never run it from a shell where `DATABASE_URL` points somewhere else by accident.
7. **Permissions.** The migration role needs `CREATE` on schema `public` (A9, A14 `schema_create=true`) and
   the application's runtime role needs `SELECT/INSERT/UPDATE/DELETE` on the new tables afterwards. If the
   migration role and the runtime role are different, the new tables are owned by the migration role and the
   runtime role will need explicit grants. That is a finding to resolve, not something to fix with broad grants.
8. **No unintended exposure.** A7, A8 and A10 are understood. If A10 shows default grants to `anon` or
   `authenticated`, decide **before** running `0002` how you will remove them from the two new tables
   (section 9), so the tables are never left exposed.
9. **Approval.** Applying `0002` to Supabase is a separate decision, not part of Task 15.1.

## 9. Decision: is migration 0003 needed?

**Update (15 December 2026): the developer's evidence (section 16.3) showed default privileges that would give
`anon` and `authenticated` every privilege on the new tables, so `0003` was approved and implemented (section 17).
The analysis below is the original decision framework and still explains the choices.** Original text: I
inspected `0001` and `0002` (read only). No migration `0003` should be written until the review shows a concrete
need. Remediation must follow the actual findings, in this order of
preference:

| Option | What it does | Preserves data and backend access? | Disruption risk | Versioned in the repo? |
|---|---|---|---|---|
| **1. Disable the Data API** (dashboard) | No auto-generated REST/GraphQL responds | yes | breaks any other component that uses it (D4) | no, project setting |
| **2. Remove `public` from exposed schemas** (dashboard) | Same effect for tables in `public` | yes | same as 1 for tables in `public` | no |
| **3. Revoke client-role grants on the application tables** (SQL, manual or `0003`) | `REVOKE ALL ON TABLE ... FROM anon, authenticated` (and `PUBLIC` if present). Keep `service_role` only if you actually need it, which this application does not | yes, if the backend is a different role from those revoked (A14) | low: affects only these tables | only if put in `0003` |
| **4. Enable RLS on `analysis_records`** (SQL, manual or `0003`) | Row policies apply to non-owner, non-bypass roles | yes **only if** the backend role is the owner or has `BYPASSRLS` (A14 `owner_or_member` / `bypasses_rls`) | high if not: the backend would see no rows | only if put in `0003` |
| **5. `ALTER DEFAULT PRIVILEGES` / "Automatically expose new tables" off** | Future tables get no client-role grants | yes | affects **every** new table in the project | no |

An additional migration `0003` would be justified only if **all** hold:

1. A7/A8 show `anon`, `authenticated` or `PUBLIC` can reach `analysis_records`, `alembic_version` or a Phase 2
   table, **or** you want the protection recorded in version control instead of only in dashboard settings;
2. you cannot or should not rely on options 1 and 2 (D4 is "yes" or "unknown", or you want defence in depth);
3. A14 shows the backend role keeps the access it needs after the change.

If `0003` is needed, constraints the author must respect (not yet implemented):

- **Idempotent and conditional.** The local test database has no `anon`, `authenticated` or `service_role`
  roles. Any `REVOKE` must be guarded (for example by checking `pg_roles`) or the local migration tests and
  fresh installs will fail.
- **Preserves data.** Revoking grants and enabling RLS change no rows.
- **Does not widen access.** The fix is `REVOKE`, not a new `GRANT`. If a connectivity problem appears, find
  out which role the backend uses (section 5) and grant only that role the four data privileges on the named
  tables. Never grant to `anon`, `authenticated` or `PUBLIC` to make something work.
- **RLS on `analysis_records` is only safe if the backend bypasses RLS.** Ownership is **one** valid strategy,
  not the only one: a login role with `BYPASSRLS` also works, and a restricted backend role could instead be
  given an explicit policy (`create policy ... to <backend_role>`). Which applies depends on A14. Do not use
  `FORCE ROW LEVEL SECURITY` unless the backend has `BYPASSRLS` or a policy, because force applies policies to
  the owner too.
- **Downgrade.** A downgrade must not silently re-open access. Prefer a downgrade that does nothing (with a
  comment), or one that only disables the RLS flag it enabled.
- **Tests.** A `db`-marked test on the disposable local database for upgrade/downgrade, and no change to the
  Phase 1 or Phase 2 repository tests.
- **Other project components.** Check D4 and A15 first. Changing default privileges or disabling the Data API is a
  project-wide change that may disrupt things this repository does not know about.

Conditions for **no** `0003`: the Data API is off or `public` is not exposed (D1/D2), the client roles hold no
privileges on the tables (A8 `(none)`), and RLS on the two new tables (from `0002`) is the only extra layer
you want. Record that evidence and stop.

## 10. Recording and sharing results safely

Remove or replace before sharing:

| Remove | Why |
|---|---|
| Project reference (the `abcd...` part in `postgres.<ref>`, host names with it, dashboard URLs containing it) | identifies the project |
| Any password, `DATABASE_URL`, API key (anon/publishable/secret/service), JWT | credentials |
| Email addresses, names of people | personal data |
| IP addresses | not needed |
| Names of other tables or schemas that are not part of this application, **if** they reveal a different business (A15) | irrelevant |

Keep: role names (`postgres`, `anon`, ...), table names of this application, privilege letters, booleans,
revision strings, counts. These queries never return customer rows. If anything that looks like application
data appears in a result, stop and do not share it.

## 11. Stage B: after migration 0002 (prepared, **do not run before `0002`**)

These checks cannot be answered until the two new tables exist. Before `0002`, every row here is
`NOT_APPLICABLE` and **their absence is not a security failure.**

Re-run **A3, A4, A5, A6, A7, A8, A10, A11, A12, A14** after `0002` and compare. Then run:

### B1. Columns of the new tables

```sql
select c.relname as table_name,
       a.attnum  as position,
       a.attname as column_name,
       format_type(a.atttypid, a.atttypmod) as data_type,
       a.attnotnull as not_null
from pg_attribute a
join pg_class c on c.oid = a.attrelid
where c.relnamespace = 'public'::regnamespace
  and c.relname in ('payment_confirmations', 'payment_assessments')
  and a.attnum > 0
  and not a.attisdropped
order by c.relname, a.attnum;
```

Expected (from `app/db/models.py` and `0002`; money is `numeric(12,2)`, times are `timestamp with time zone`):

| Table | Columns |
|---|---|
| `payment_confirmations` | `id` uuid, `analysis_id` uuid, `session_key` varchar(64), `kind` varchar(24), `candidate_id` varchar(8) null, `amount` numeric(12,2), `currency` varchar(3), `extracted_amount` numeric(12,2) null, `differs_from_extracted` boolean, `revision` smallint, `created_at`, `updated_at`, `expires_at` (timestamptz) |
| `payment_assessments` | `id` uuid, `analysis_id` uuid, `session_key` varchar(64), `confirmation_id` uuid null, `confirmation_revision` smallint null, `outcome` varchar(32), `proposed_amount` numeric(12,2), `result` jsonb, `created_at`, `expires_at` (timestamptz) |

Concern: `double precision`/`real` for any money column, or a column that is not in the list (`REVIEW`).

### B2. Constraints (primary key, unique, foreign keys with cascade, checks)

```sql
select c.relname as table_name,
       con.conname as constraint_name,
       case con.contype when 'p' then 'primary key' when 'u' then 'unique'
                        when 'f' then 'foreign key' when 'c' then 'check'
                        else con.contype::text end as kind,
       pg_get_constraintdef(con.oid) as definition
from pg_constraint con
join pg_class c on c.oid = con.conrelid
where c.relnamespace = 'public'::regnamespace
  and c.relname in ('payment_confirmations', 'payment_assessments')
order by c.relname, con.conname;
```

Expected: both tables have a primary key on `id` and a foreign key `analysis_id` to
`analysis_records(id)` ending in `ON DELETE CASCADE`. `payment_confirmations` has a unique constraint on
`analysis_id`. Checks exist for the session key length, kind, positive amounts, `currency = 'INR'`,
`revision >= 1` and the five outcomes. **`payment_assessments` has no foreign key to a confirmation** (history
must survive a replacement).

### B3. Indexes

```sql
select tablename, indexname
from pg_indexes
where schemaname = 'public'
  and tablename in ('payment_confirmations', 'payment_assessments')
order by tablename, indexname;
```

Expected: the primary key indexes, the unique index on `payment_confirmations.analysis_id`,
`ix_payment_confirmations_expires_at`, `ix_payment_assessments_analysis_id`, `ix_payment_assessments_expires_at`.

### B4. Expected state of the Stage A queries after 0002

| Query | Expected after `0002` | If different |
|---|---|---|
| A3 | `0002` | not migrated, or something else ran: `BLOCKED` |
| A4 | all four `EXISTS` | `BLOCKED` |
| A5 | both payment tables `rls_enabled = true`, `rls_forced = false`, owner is your migration role | RLS off: `BLOCKED` (the migration did not do what the code says) |
| A6 | both payment tables `policy_count = 0` | a policy appeared: review it |
| A7/A8 | `anon`/`authenticated`: `(none)` ideally. If A10 granted defaults: privileges exist but RLS hides rows | grants present: `REVIEW`, decide revoke or `0003` before the live run |
| A10 | unchanged from Stage A | changed: someone altered defaults |
| A14 | backend role all `true` on both new tables | `BLOCKED` for the live run |
| A11, A12 | none | `REVIEW` |

### B5. Confirmation and assessment persistence compatibility (not SQL)

These need the application, not the SQL Editor, and belong to Task 16 and a separately authorised hosted run.
Until then they are `NOT_VERIFIED`:

- `uv run alembic current` reports `0002 (head)`.
- Readiness with `PERSISTENCE_MODE=postgres` reports the database `operational`.
- One synthetic confirm, assess and retrieve round trip (with a restart) works as it did on the local database.
- `anon` cannot read the new tables (an HTTP check against the project's REST URL with the public key is
  possible, but would be a separate authorised action, not run by the agent).

## 12. When remediation is required

| Finding | Action | Who |
|---|---|---|
| `anon`/`authenticated`/`PUBLIC` can `SELECT`/`INSERT`/`UPDATE`/`DELETE` an application table and the Data API exposes `public` | **Fix before live use or public deployment**: option 1, 2 or 3 of section 9. Prefer fixing before `0002`. | you |
| Client-role `TRUNCATE`/`REFERENCES`/`TRIGGER` on a table with RLS on | `REVIEW`. Revoke at your convenience. | you |
| Readable view or Realtime publication over an application table | Remove the view or publication, or restrict it, before live use | you |
| Policy to `anon`/`public` on an application table | Remove it unless the table is meant to be public (these never are) | you |
| Backend role lacks a needed privilege | Grant that **one role** the minimum privileges on those tables only | you |
| Backend role is neither owner nor `BYPASSRLS` and RLS is on | Do not enable RLS there yet. Decide owner, `BYPASSRLS` or an explicit policy (section 9) | you, with the agent's help |
| New tables got default client grants after `0002` | Revoke on those tables (manual) or `0003` | you decide |
| No backup and no accepted recovery plan | Do not run `0002` | you |

## 13. What to send back for Task 15.2

Reply with a copy of the section 7 table filled in, plus these results **as text** (redacted per section 10):

1. A1, A2, A3 results.
2. A4 and A4b results.
3. A5, A6 results.
4. A7 and A8 results (the four tables by the four roles).
5. A9, A9b results.
6. A10 results (all rows).
7. A11, A12, A13 results (empty is fine: say "no rows").
8. The diagnostic output (section 5) and the A14 result using its `backend_role`.
9. Dashboard observations D1 to D9 (on/off, lists, no keys).
10. Your answer to D4 (does anything else use the Data API?) and D6 (backup plan chosen).
11. Any error text from a query, with the query number.

I will then fill the findings table with PASS/REVIEW/BLOCKED only where your evidence supports it, and propose
(without applying) remediation. Nothing is changed until you decide.

## 14. Sources

Fetched on the day of writing. Re-check them: Supabase is changing platform defaults.

- Securing your API (grants, default privileges, revoking, disabling the Data API):
  <https://supabase.com/docs/guides/database/hardening-data-api>
- Row Level Security (grants and policies, views, bypassing RLS):
  <https://supabase.com/docs/guides/database/postgres/row-level-security>
- Using Custom Schemas (exposed schemas; `public` is exposed by default):
  <https://supabase.com/docs/guides/api/using-custom-schemas>
- PostgreSQL: [`pg_default_acl`](https://www.postgresql.org/docs/current/catalog-pg-default-acl.html),
  [`aclexplode`](https://www.postgresql.org/docs/current/functions-info.html),
  [row security](https://www.postgresql.org/docs/current/ddl-rowsecurity.html).

## 15. What this document does not claim

- It does not claim the hosted database is secure, or insecure. It claims nothing about the hosted
  database, because nothing was checked.
- Local test results (RLS flag set, no policies) do not demonstrate restricted-role behaviour on Supabase: the
  local database owner bypasses RLS.
- RLS being enabled does not by itself prove the configuration is appropriate.
- The queries have not been run by the agent against any database.

## 16. Review evidence reported by the developer (15 December 2026)

Everything in this section is **developer-reported**. The agent did not run these checks and did not see the
raw results. "PASS" below means "the reported value is the expected one", not "the agent verified it". Hosted
restricted-role behaviour (what `anon` and `authenticated` actually get from the Data API) has **not** been
tested: only catalogue metadata was read.

### 16.1 Project and platform

| Item | Reported |
|---|---|
| Dedicated Supabase project | yes |
| Plan | Free |
| Hosted PostgreSQL version | 17.12 |
| Local `pg_dump` and `pg_restore` versions | 17.12 (they match the server) |
| Existing automatic backup | **unavailable** |
| Data API | **enabled** |
| Exposed schemas | `graphql_public`, `public` |
| "Automatically expose new tables" toggle | **unconfirmed** |
| Security advisor warnings | none reported |
| Hosted Alembic revision | `0001` |

### 16.2 Hosted objects and permissions today (existing tables only)

| Check | Reported | Status |
|---|---|---|
| `analysis_records` | exists, owner `postgres`, **RLS enabled**, FORCE RLS off | PASS (reported). Note: RLS is **on** although no migration enabled it. Someone or something enabled it. Migration `0003` makes it explicit and repeatable |
| `alembic_version` | exists, owner `postgres`, RLS **disabled** | REVIEW (low). `0003` does not change it (out of scope, no client privileges reported) |
| `payment_confirmations`, `payment_assessments` | missing | NOT_APPLICABLE (expected before the migration) |
| Policies on application tables | none | PASS (reported) |
| Effective `anon` and `authenticated` privileges on both existing tables | `SELECT`, `INSERT`, `UPDATE`, `DELETE`, `TRUNCATE` all false | PASS (reported) for those five. `REFERENCES`, `TRIGGER` (and `MAINTAIN`) were **not reported**: NOT_VERIFIED |
| `postgres` and `service_role` on both tables | all five true | recorded. Expected. See the remaining limitation in 17.6 |
| Roles | `anon`, `authenticated`: no login, not superuser, no `BYPASSRLS`. `postgres`: login, not superuser, `BYPASSRLS`. `service_role`: no login, not superuser, `BYPASSRLS` | PASS (reported) |
| `public` schema | `anon`, `authenticated`, `service_role`: `USAGE` yes, `CREATE` no. `postgres`: both yes | PASS (reported) |
| Dependent views | no rows from a supplied `information_schema` query | PASS (reported, but a different query from A11. Re-run A11 if you want the broader `pg_views` check) |
| Realtime publication | no rows | PASS (reported) |
| Backend diagnostic | role `postgres` (session role `postgres`), database `postgres`, not superuser, **bypasses RLS**, schema usage and create true, can read, insert and delete `analysis_records` | PASS (reported). `UPDATE` was not reported: NOT_VERIFIED |

What the backend role result means: the FastAPI backend connects as `postgres` with `BYPASSRLS`. **RLS therefore
protects the tables only from the Data API roles, never from the backend.** It also means enabling RLS on a table
cannot lock the backend out.

### 16.3 Important finding: default privileges for future tables

| Finding | Detail |
|---|---|
| Default table privileges in `public` for objects created by `postgres`, and also by `supabase_admin` | grant `DELETE`, `INSERT`, `MAINTAIN`, `REFERENCES`, `SELECT`, `TRIGGER`, `TRUNCATE`, `UPDATE` to `anon`, `authenticated`, `postgres` and `service_role` |
| Consequence for migration `0002` | the new payment tables would inherit all of those privileges for `anon` and `authenticated`. `0002` enables RLS (so rows are hidden from those roles) but does not revoke the grants (so `TRUNCATE` and similar privileges would remain) |
| Status | REVIEW, **remediated for the three application tables by `0003` (not yet applied to Supabase)**. The default privileges themselves are **not** changed (that is a project-wide decision, section 17.7) |

An observation that cannot be explained from the evidence: the existing tables show **no** client privileges
although the defaults would have granted them. Possibilities include the defaults having been changed after the
tables were created, or an earlier manual `REVOKE`. This is why `0003` acts on the actual state and verifies the
result instead of assuming it.

### 16.4 Dashboard and operational observations

| Item | Status |
|---|---|
| Data API enabled, `public` exposed | recorded. The exposure path exists, so the database-layer privileges matter. REVIEW until `0003` is applied and re-checked |
| "Automatically expose new tables" toggle | NOT_VERIFIED. It affects **future** tables only |
| Whether another component uses this project's Data API (D4) | NOT_VERIFIED. Not reported. This is why `0003` does not disable the Data API |
| API keys and who holds a secret/service key | NOT_VERIFIED |
| Backups | the free plan reports no automatic backup. **A manual backup is pending until the developer confirms it** (section 17.8). BLOCKS the hosted migration |
| Advisors | none reported: PASS (reported) |

### 16.5 Still unverified review fields

- `REFERENCES`, `TRIGGER`, `MAINTAIN` effective privileges for `anon` and `authenticated` on existing tables.
- Privileges granted to `PUBLIC` (A7) on the existing tables.
- Backend `UPDATE` privilege (A14).
- The "Automatically expose new tables" setting, other users of the Data API, API key custody.
- The result of the hosted `0001` to `0003` upgrade.
- Hosted restricted-role behaviour (a request with the public key against the REST endpoint). This would be a
  separate authorised action. It is not covered by catalogue queries.
- Backup status.

## 17. Remediation: migration 0003 (written, locally verified only)

File: `backend/alembic/versions/0003_restrict_application_table_privileges.py`. Revision `0003`, down revision
`0002`. Migrations `0001` and `0002` were not edited.

### 17.1 Exact changes (only `public.analysis_records`, `public.payment_confirmations`, `public.payment_assessments`)

For each of the three tables, in one anonymous block:

1. `ALTER TABLE public.<t> ENABLE ROW LEVEL SECURITY` (no `FORCE`, no policy created).
2. `REVOKE ALL PRIVILEGES ON TABLE public.<t> FROM PUBLIC`.
3. For each of `anon` and `authenticated` **that exists in `pg_roles`**:
   `REVOKE ALL PRIVILEGES ON TABLE public.<t> FROM <role>`.

`ALL PRIVILEGES` lets the server expand the privileges it supports, so no PostgreSQL 17-only name (`MAINTAIN`)
is hardcoded and the migration works on older servers. On a PostgreSQL without those roles (a normal local
installation) step 3 does nothing.

Then it **verifies and fails closed**. It raises (rolling back the whole upgrade) if, for any of the three tables,
RLS is off, or `PUBLIC`/`anon`/`authenticated` still appears in the table ACL, or `anon`/`authenticated` still has
any of `SELECT`, `INSERT`, `UPDATE`, `DELETE`, `TRUNCATE`, `REFERENCES`, `TRIGGER` **including through role
membership or another grantor**. So revoking direct grants is not assumed to be enough: the effective check runs
inside the migration.

It does **not**: change `service_role` or `postgres`; change ownership; change default privileges; touch
`alembic_version`, other tables, other schemas, sequences or roles; create policies; use `FORCE`; grant anything;
create or drop roles; change any row.

### 17.2 RLS configuration

RLS enabled on all three tables, no policies, not forced. Result for roles that are neither owner nor
`BYPASSRLS` (`anon`, `authenticated`): no rows, and after the revokes no table privilege either. The backend
(`postgres`, owner, `BYPASSRLS`) is unaffected.

### 17.3 Downgrade (intentionally not a full reversal)

`downgrade()` does nothing, on purpose. The privileges that were removed were platform defaults that differ
between installations, so they cannot be restored exactly, and restoring them (or disabling RLS) would re-open
access. Consequences, stated plainly:

- `alembic downgrade 0002` leaves the three tables with RLS enabled and without the client privileges.
- `alembic downgrade 0001` drops the payment tables (as before) but `analysis_records` keeps RLS enabled and the
  revoked privileges: **the original security configuration is not restored.**
- **Migration `0003` is therefore intentionally not fully reversible.** To loosen anything, grant exact
  privileges to exact roles by hand after review.

### 17.4 One transaction for `0001` to `0003`

Inspection of `alembic/env.py` and the migrations: `context.begin_transaction()` wraps the whole run;
`transaction_per_migration` is not set (default False); PostgreSQL DDL is transactional; neither migration
contains `COMMIT`, autocommit or an isolation change. Verified by test, with a failure injected through a copy of
the migration directory that adds a failing revision `0004` (the committed files are not edited):

- `0001` to `0004` with a failing `0004`: afterwards the database is still at `0001`, no payment tables exist,
  `analysis_records` is unchanged. So `0002` and `0003` are not committed separately.
- `0002` to `0004` with a failing `0004`: the revokes of `0003` are rolled back too.

So the hosted upgrade `0001` to `0003` is one transaction: there is no committed intermediate state with payment
tables and client privileges. (A failure of the connection itself during the final commit is handled by
PostgreSQL's transaction atomicity: either everything or nothing.)

### 17.5 Local verification (disposable `kavach_test` only; no hosted action)

Done on the local PostgreSQL by `tests/db/test_security_migration.py` and the existing `db` suite:

| Check | Result |
|---|---|
| Upgrade `0001` to `0003` in one step; Phase 1 row unchanged | tested |
| Upgrade `0002` to `0003`; every payment row and snapshot identical afterwards (byte-for-byte as text) | tested |
| Repeated `upgrade head` | stable (flags and ACLs identical) |
| Revision after upgrade, script head | `0003` |
| RLS enabled, not forced, no policies, ownership unchanged | tested |
| Grants to `PUBLIC` removed, owner keeps access | tested |
| The role loop revokes from an existing role | tested with the predefined role `pg_monitor` (no role was created) |
| Fail-closed verification when a role keeps an effective privilege | tested with `pg_read_all_data` (the migration raises and nothing changes) |
| Normal PostgreSQL without `anon`/`authenticated` | tested (the roles are absent locally) |
| Downgrade keeps the restrictions | tested |
| One-transaction behaviour, failure injection | tested (two cases) |
| Customer journey, confirmation, correction, assessment, retrieval, historical immutability, session isolation, expiry cascade | the existing journey and `db` tests run at head `0003`; all pass |

**Not verified:** the real `anon` and `authenticated` roles (they do not exist locally and roles are
cluster-wide, so none were created); hosted restricted-role behaviour; the effect on the Supabase Data API; any
hosted state. A table owner reading rows locally is not evidence that RLS is enforced. RLS enforcement against a
restricted role remains **unverified**.

### 17.6 Remaining limitations

- **`service_role` and `postgres` keep every privilege and `BYPASSRLS`.** Anyone holding the project's secret
  (service) key can read and write these tables through the Data API, and `postgres` is the backend. `0003` does
  not change this (a separate justification and approval would be needed). Keep that key off clients and out of
  the repository.
- **Default privileges are unchanged.** Any **future** table created in `public` will again be granted to
  `anon` and `authenticated`. The next migration that creates a table must also restrict it (or the project
  default must be changed, section 17.7).
- **`alembic_version` is untouched** (RLS off, no client privileges reported).
- **The Data API stays enabled** and `public` stays exposed. With `0003` applied, `anon` and `authenticated` hold
  no privileges on the three tables, so requests are expected to be denied. That expectation is verified only
  after the hosted migration (section 18).
- Privileges granted by a role other than the owner may survive a revoke by the owner. The migration's
  verification would then raise, and nothing would be applied.
- RLS with no policies is a second layer behind the grants, not a substitute for them.

### 17.7 Deliberately not done

Disabling the Data API, removing `public` from the exposed schemas, changing "Automatically expose new tables"
and `ALTER DEFAULT PRIVILEGES`. Each affects the whole project and D4 (other users) is unknown. They remain
options for the developer.

### 17.8 Before applying to Supabase (all by the developer)

1. **Backup.** The free plan has no automatic backup. Take a manual logical backup, or write down that the
   synthetic data may be recreated. The local `pg_dump` (17.12) matches the server (17.12). Example, run by you,
   with the connection string supplied through a secure prompt and not stored (the dump holds the schema and
   data, so keep it out of the repository):
   ```bash
   read -rs SUPABASE_DB_URL        # paste the pooler URL in plain postgresql:// form, no +asyncpg
   pg_dump "$SUPABASE_DB_URL" --format=custom --schema=public --file="$HOME/kavach-pre-0003.dump"
   pg_restore --list "$HOME/kavach-pre-0003.dump" | head -20   # confirms the file is readable
   unset SUPABASE_DB_URL
   ```
   Backup status stays **pending** until you confirm it.
2. **Target.** Confirm the project and that `DATABASE_URL` points to it (the diagnostic in section 5 prints the host).
3. **Revision.** `uv run alembic current` reports `0001 (head)`.
4. **One command.** `uv run alembic upgrade head` applies `0002` and `0003` together. Do not run `0002` alone.
5. **After.** Run section 18 and send back the results.

## 18. Read-only queries to run after the hosted migration

Run in the Supabase SQL Editor, one at a time. They read catalogue metadata only: no customer rows, no
amounts, no session keys, no credentials. Expected values assume `0001` to `0003` succeeded. Record results the
same way as before (section 10 explains what to remove).

Reuse these queries from earlier sections, with the expected result shown:

| Check | Query | Expected |
|---|---|---|
| Actual revision | A3 | `0003` |
| All application tables present | A4 | the four tables `EXISTS` as `table` |
| Ownership, RLS, FORCE | A5 | `analysis_records`, `payment_confirmations`, `payment_assessments`: owner `postgres`, `rls_enabled = true`, `rls_forced = false`. `alembic_version` RLS may stay `false` |
| Policies | A6 | `policy_count = 0` everywhere |
| Backend access | A14 with `postgres` | `SELECT`, `INSERT`, `UPDATE`, `DELETE` true on all three data tables, `bypasses_rls = true` |
| Default privileges unchanged | A10 | the same rows as before (`0003` does not alter them) |
| Views, publications | A11, A12 | no rows |
| Schema, constraints, indexes | B1, B2, B3 (section 11) | as described there |

New queries for the privilege result:

**C1. Direct grants to PUBLIC, `anon`, `authenticated` on the three tables (expect no rows)**

```sql
select c.relname,
       case when a.grantee = 0 then 'PUBLIC' else pg_get_userbyid(a.grantee)::text end as grantee,
       string_agg(a.privilege_type, ', ' order by a.privilege_type) as privileges
from pg_class c
cross join lateral aclexplode(coalesce(c.relacl, acldefault('r', c.relowner))) as a
where c.relnamespace = 'public'::regnamespace
  and c.relname in ('analysis_records', 'payment_confirmations', 'payment_assessments')
  and (a.grantee = 0
       or a.grantee in (select oid from pg_roles where rolname in ('anon', 'authenticated')))
group by c.relname, 2
order by 1, 2;
```

- Expected: **no rows**. Any row means `0003` did not take effect: `BLOCKED`.

**C2. Effective privileges for `anon` and `authenticated`, including `REFERENCES`, `TRIGGER` and `MAINTAIN`**

(The hosted server is PostgreSQL 17.12, so `MAINTAIN` is valid. Do not run this query on a server older than 17.)

```sql
with t(relname) as (
  values ('analysis_records'), ('payment_confirmations'), ('payment_assessments')
),
r(rolname) as (
  values ('anon'), ('authenticated')
),
p(priv) as (
  values ('SELECT'), ('INSERT'), ('UPDATE'), ('DELETE'), ('TRUNCATE'),
         ('REFERENCES'), ('TRIGGER'), ('MAINTAIN')
)
select t.relname, r.rolname,
       case
         when c.oid is null  then 'TABLE_MISSING'
         when ro.oid is null then 'ROLE_MISSING'
         else coalesce((select string_agg(p.priv, ', ' order by p.priv)
                        from p
                        where has_table_privilege(ro.oid, c.oid, p.priv)), '(none)')
       end as effective_privileges
from t
cross join r
left join pg_class c
       on c.relname = t.relname and c.relnamespace = 'public'::regnamespace and c.relkind in ('r', 'p')
left join pg_roles ro on ro.rolname = r.rolname
order by 1, 2;
```

- Expected: `(none)` in all six rows. Anything else: `BLOCKED` for live use.

**C3. The roles that are still privileged (report only, no change expected)**

```sql
with t(relname) as (
  values ('analysis_records'), ('payment_confirmations'), ('payment_assessments')
)
select t.relname,
       pg_get_userbyid(c.relowner) as owner,
       c.relrowsecurity as rls_enabled,
       c.relforcerowsecurity as rls_forced,
       has_table_privilege('service_role', c.oid, 'SELECT') as service_role_can_select,
       has_table_privilege('postgres', c.oid, 'SELECT') as postgres_can_select
from t
join pg_class c on c.relname = t.relname and c.relnamespace = 'public'::regnamespace
order by 1;
```

- Expected: `service_role_can_select = true` and `postgres_can_select = true` (the documented remaining
  limitation, section 17.6), RLS enabled, not forced.

**C4. Row security is not bypassable by client roles (attributes)**

```sql
select rolname, rolbypassrls, rolsuper, rolcanlogin
from pg_roles
where rolname in ('anon', 'authenticated')
order by 1;
```

- Expected: both `false`, `false`, `false`.

**C5. Confirmation that nothing else changed (names only)**

```sql
select c.relname, c.relrowsecurity as rls_enabled
from pg_class c
where c.relnamespace = 'public'::regnamespace
  and c.relkind in ('r', 'p')
order by 1;
```

- Expected: the three application tables with `true`, `alembic_version` as before, and any other table you own
  unchanged from what you knew.

Status of these items stays `NOT_VERIFIED` until you send the results. A PASS requires: C1 no rows, C2 all
`(none)`, A3 `0003`, A5 RLS true on the three tables, A14 true for the backend role. **Hosted restricted-role
behaviour (an actual request with the public key) is still a separate step.**

## 19. Task 15 closure: what is still open

| Item | Status |
|---|---|
| 15.1 documents and queries | done |
| Initial hosted review evidence | recorded, developer-reported (section 16) |
| 15.3 remediation migration `0003` written and locally verified | done (agent) |
| 15.4 hosted backup | pending (developer) |
| 15.4 hosted upgrade `0001` to `0003` | pending (developer, authorisation required) |
| 15.4 post-migration verification (section 18) | pending (developer) |
| Hosted restricted-role verification | pending, and not covered by catalogue queries |
| Unconfirmed fields (16.5) | pending |
| Task 15 as a whole | **superseded by section 20: complete at the metadata level (15 December 2026, developer-reported). Optional hardening is Task 15.5** |

## 20. Hosted migration evidence (developer-reported, 15 December 2026)

**Everything here was collected by the developer. The agent did not connect to Supabase, run these queries or
see the raw results.** "Passed" means the reported value matches the expected value. The query numbers below
are the developer's own numbering (Query 11 to 16), not the A/B/C labels of the earlier sections.

### 20.1 Before the migration

| Item | Reported |
|---|---|
| Hosted Alembic revision | `0001` |
| Connection | Supabase Session Pooler. PostgreSQL 17.12 |
| Backend role | `postgres`, bypasses RLS |
| `analysis_records` | RLS enabled. Anonymous and authenticated CRUD and `TRUNCATE` denied |

### 20.2 Backup (not stored, not committed)

| Item | Reported |
|---|---|
| What | a custom-format dump of the `public` schema |
| Size | 12400 bytes |
| Checks | `pg_restore --list` succeeded, and the whole archive decoded to `/dev/null` without error. `analysis_records` and `alembic_version` definitions and data entries were present |
| Not done | no restore into another database, so restorability is **listed and decoded, not restored** |

The archive must not be stored in the repository or shared.

### 20.3 The migration and what was checked afterwards

| Step | Reported | Status |
|---|---|---|
| Command | `AI_PROVIDER=mock PERSISTENCE_MODE=postgres uv run alembic upgrade 0003`, exit status 0. This applied `0002` and `0003` in one Alembic upgrade (one transaction, see section 17.4) | done |
| `alembic current` | `0003 (head)` | PASS (reported) |
| Query 11 | `alembic_version = 0003` | PASS (reported) |
| Query 12 | `analysis_records`, `payment_confirmations`, `payment_assessments`: owner `postgres`, RLS **true**, FORCE RLS **false** | PASS (reported) |
| Query 13 | for each of the three tables and both `anon` and `authenticated`: `SELECT`, `INSERT`, `UPDATE`, `DELETE`, `TRUNCATE`, `REFERENCES`, `TRIGGER`, `MAINTAIN` all **false**. 3 tables x 2 roles x 8 privileges = **48 effective checks, all false** | PASS (reported). This closes the gap noted in 16.5 for `REFERENCES`, `TRIGGER`, `MAINTAIN` on these tables |
| Query 14 | no `PUBLIC` table grants | PASS (reported) |
| Query 15 | no application RLS policies | PASS (reported) |
| Query 16 | `postgres` has `SELECT`, `INSERT`, `UPDATE`, `DELETE` on all three tables | PASS (reported). This also settles the backend `UPDATE` gap from 16.5 |
| Hosted mock HTTP run (`AI_PROVIDER=mock`, `PERSISTENCE_MODE=postgres`, `PROMPT_VERSION=v1`) | readiness: ready, database operational, analysis store operational, mock provider operational | PASS (reported) |
| English demonstration | 10/10 passed | PASS (reported) |
| Hindi demonstration | 10/10 passed | PASS (reported) |
| Backend stopped afterwards | yes | |

The mock runs use the real application, the real hosted database and the mock AI provider. They show that
confirmation, correction, assessment, retrieval, session isolation and the Hindi warnings work against the
migrated hosted tables. They do **not** show anything about Gemini.

### 20.4 What these results do and do not establish

| Topic | Status |
|---|---|
| Metadata-level permission verification: RLS on, no `PUBLIC` grants, no `anon`/`authenticated` effective privileges, no policies, ownership, backend privileges | **done** (developer-reported) |
| **Actual restricted-role Data API verification** (a request with the public key against the REST endpoint is refused) | **not done.** The metadata says `anon` and `authenticated` hold no privileges, so a request is expected to be denied, but it was not tried. Optional for this synthetic demonstration (see 20.5) |
| Hosted schema constraints, columns and indexes (queries B1, B2, B3 of section 11) | **not independently queried.** The mock runs exercise the tables functionally, which is not the same as checking the constraint definitions. Local verification covered them |
| "Automatically expose new tables" dashboard setting | **unconfirmed.** It only affects tables created in the future |
| Other users of the project's Data API (D4) | **unconfirmed** (not reported). The Data API stays enabled and `public` stays exposed |
| API key custody (who holds the secret/service key) | **unconfirmed** |
| Backend role `postgres` has `BYPASSRLS` | **accepted, by design.** RLS protects only against the Data API roles. It does not constrain the backend, so the backend must stay trusted and its credentials private |
| `service_role` keeps every privilege and `BYPASSRLS` | **accepted limitation** (section 17.6). Its secret key must stay server-side. It was not changed |
| Future tables | default privileges still grant to `anon` and `authenticated`. Any new table in `public` needs its own restriction |
| Manual purge | expired rows are hidden but removed only by `python -m app.maintenance purge-expired`. No scheduler exists |
| TLS certificate identity | `DB_SSL_MODE=require` encrypts but does not verify the server certificate. Unchanged limitation |
| Backup restorability | listed and fully decoded, not restored |

### 20.5 Is anything still mandatory for Task 15?

Task 15's acceptance criterion (tasks.md): *the document records, without overclaiming, Data API exposure, RLS
state and role privileges for the three tables, the connection role, and a decision on a `0003` migration.*

- Data API exposure: recorded (enabled, `public` and `graphql_public` exposed).
- RLS state and role privileges of the three tables: recorded after the migration (20.3).
- Connection role: `postgres` (owner, `BYPASSRLS`), recorded.
- Decision on `0003`: made, implemented, applied and verified at the metadata level.

**No mandatory check remains for the synthetic hackathon verification.** The items in 20.4 are either recorded
limitations or optional hardening. Two inexpensive optional checks you may run if you want stronger evidence
(neither blocks anything):

1. **Restricted-role request.** From your own machine, using the project's *public* (publishable/anon) key, which
   is designed to be public, and **never the secret key**:
   ```bash
   curl -s -o /dev/null -w "%{http_code}\n" \
     -H "apikey: $SUPABASE_PUBLISHABLE_KEY" \
     "https://<project-ref>.supabase.co/rest/v1/analysis_records?select=id&limit=1"
   ```
   Expected: `401`, `403` or an error body about permissions (not `200` with rows). Do not paste the key or the
   project reference anywhere. Record only the status code.
2. **Hosted schema.** Run queries B1, B2 and B3 (section 11) and compare with the expectations there.

## 21. Hosted migration 0004 evidence (Phase 3 Task 15.1, 15 December 2026)
**Who collected what.** The developer ran the tools. The agent did not connect to Supabase, run the migration or
take the backup. The agent read the two sanitised reports and the backup manifest on disk
(`backend/artifacts/evaluations/incident_migration_preflight.json`, `incident_migration_postflight.json`, and the
manifest beside the archive) and did **not** open, decode, hash or restore the archive. The reports are produced by
`scripts/verify_incident_migration.py`. The agent cannot independently prove they came from the hosted database, so
this is developer evidence, not independent verification. Offline tests of the tools (synthetic metadata, and the
disposable local database) show the tools work. They show nothing about Supabase.

### 21.1 Developer-reported figures compared with the reports
| Reported | Found in the artifacts | Result |
|---|---|---|
| `alembic current` 0003, `alembic heads` 0004 (head) before | Preflight P01 revision `0003`, P02 repository head `0004` | consistent |
| Preflight passed | `status: pass`, 18 checks (P01 to P18), none failed, 14 read-only statements, read-only transaction confirmed | consistent |
| `pg_dump` and `pg_restore` 17.12 | Manifest: `pg_dump (PostgreSQL) 17.12 (Homebrew)`. Server 17.12. `pg_restore` version is not in any artifact | `pg_dump` consistent, `pg_restore` developer-reported only |
| Backup at revision 0003, size 32443 bytes | Manifest: revision `0003`, 32443 bytes, format `custom`. The archive file on disk is 32443 bytes | consistent |
| Table-of-contents and full-decode validation passed | Manifest lists both validations. `restore_tested: false` | consistent |
| No restoration test | `restore_tested: false` | consistent |
| Postflight revision 0004, status passed, read-only confirmed | `status: pass`, Q01 revision `0004`, 18 statements, `read_only_confirmed: true`. All 21 checks pass | consistent |
| Application ready, mock AI, postgres persistence, database and analysis store operational | no artifact | **developer-reported only** |
| English demo 10/10, 77 checks. Hindi demo 10/10, 77 checks. Combined 20/20 and 154 | no artifact. 77 + 77 = 154 | **developer-reported only** |
| `alembic upgrade 0004` exit status | not reported. Revision `0004` in the postflight shows it took effect | inferred, not stated |

Timeline from the reports: preflight 16:40:02Z, backup 16:40:35Z (12.2 s), postflight 16:41:55Z. The postflight
"incidents is empty" check passed, so it ran before the demonstrations.

### 21.2 Hosted state of `incidents` after the migration (postflight, all required checks PASS)
| Item | Result |
|---|---|
| Alembic revision | `0004` |
| Table | `public.incidents`, an ordinary table, owned by `postgres` (the owner of the three earlier tables) |
| RLS | enabled |
| FORCE RLS | **off**, as the migration intends (it does not use `FORCE`) |
| Policies | none |
| `PUBLIC` grants | none |
| `anon` and `authenticated` effective privileges | none of the eight (`SELECT`, `INSERT`, `UPDATE`, `DELETE`, `TRUNCATE`, `REFERENCES`, `TRIGGER`, `MAINTAIN`). `MAINTAIN` was checked because the server is 17.12 |
| Grantees | only roles the earlier tables already grant to. The preflight shows those as `postgres` and `service_role`. The postflight does not store the incidents grantee list itself, so this is the check's result, not a listed fact |
| Backend connection role | `postgres`: not a superuser, **bypasses RLS**, has schema `USAGE` and `CREATE`, and has `SELECT`, `INSERT`, `UPDATE`, `DELETE` on `incidents` |
| Columns | 19, with the expected types and nullability |
| Constraints | 18: 1 primary key, 1 unique, 16 checks, no foreign key (compared by name and kind) |
| Indexes | `pk_incidents`, `uq_incidents_demo_reference`, `ix_incidents_expires_at` (btree on `expires_at`) |
| Rows | 0 before the demonstrations |

### 21.3 The earlier three tables and the project defaults
| Item | Result |
|---|---|
| Owner, RLS, FORCE RLS, ACL fingerprint, policies, grantees of `analysis_records`, `payment_confirmations`, `payment_assessments` | unchanged from the preflight snapshot (RLS on, FORCE RLS off, no policies, grantees `postgres` and `service_role`) |
| `anon` and `authenticated` on those tables | still no privilege, and no `PUBLIC` grant |
| Database default privileges | unchanged: the same fingerprint before and after, 300 entries |
| PostgreSQL server version | 17.12 before and after |

### 21.4 Backup
| Item | Detail |
|---|---|
| Archive | `~/Documents/Paytm-Kavach-Backups/kavach-hosted-20261215T164035Z-rev0003.dump` and its `.manifest.json`, mode 0600, outside the repository, never committed |
| Scope | schema `public` only: the three application tables, their data, `alembic_version`, and their grants and RLS settings |
| Excluded | Supabase-managed schemas (auth, storage, realtime and others) and cluster roles |
| Validated | `pg_dump` exit status, non-empty file, `pg_restore --list`, a complete decode to a discard destination. A SHA-256 is in the manifest |
| **Not done** | **No restore into any database.** The archive is known to decode. It is not known to restore |

### 21.5 Limitations that remain
| Topic | Status |
|---|---|
| Backend role | privileged: `postgres` bypasses RLS. RLS protects only against the Data API roles, so backend credentials must stay private |
| `service_role` | keeps its privileges and `BYPASSRLS`. Its secret key must stay server-side |
| Restricted-role Data API request | **not tried**, for `incidents` or the earlier tables. Metadata only |
| TLS certificate identity | `DB_SSL_MODE=require` encrypts the client-to-pooler leg and does **not** verify the certificate. `pg_stat_ssl` (TLS 1.3) describes only the pooler-to-database leg |
| Future tables | the 300 default privilege entries are unchanged. A new table in `public` can inherit client grants. `0004` revoked them for `incidents` explicitly, and any later table needs its own restriction |
| Constraint and index definitions | compared by name, kind and the expiry index's method, not by full definition text |
| Backup | not restore-tested. Excludes Supabase-managed schemas and roles |
| Expiry | expired incidents are hidden at once but removed only by `python -m app.maintenance purge-expired`. No scheduler |
| Demonstration rows | the hosted demos wrote synthetic incident rows. They expire after 24 hours or can be purged |
| Data | synthetic throughout |
| Certification | this is a metadata check for a hackathon prototype. It is **not** an independent security audit or certification |
