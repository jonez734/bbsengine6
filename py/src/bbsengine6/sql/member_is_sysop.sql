-- Reusable, narrow sysop predicate for applications that must gate admin UI.
-- The underlying member flag tables stay private to the zoid6-owned definer.
CREATE OR REPLACE FUNCTION engine.member_is_sysop(membermoniker TEXT)
RETURNS BOOLEAN
LANGUAGE SQL
STABLE
SECURITY DEFINER
SET search_path = pg_catalog
AS $member_is_sysop$
    SELECT engine.checkmemberflag('SYSOP', $1)
$member_is_sysop$;

ALTER FUNCTION engine.member_is_sysop(text) OWNER TO zoid6;
GRANT SELECT (moniker) ON engine.member TO zoid6;
GRANT EXECUTE ON FUNCTION engine.checkmemberflag(text, text) TO zoid6;
REVOKE ALL ON FUNCTION engine.member_is_sysop(text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION engine.member_is_sysop(text)
    TO web, term, sysop, member;
