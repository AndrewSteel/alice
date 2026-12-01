-- PROJ-128: search tools as a service (alice-search-tools).
-- get_document_details and get_email_body are replaced by get_source_details; the exact structured queries
-- are new. Role template `haushalt` and the permissions of existing household members follow the new tool
-- names (roles with '*' keep it). Idempotent.

CREATE OR REPLACE FUNCTION pg_temp.proj128_tools(old JSONB) RETURNS JSONB AS $$
    SELECT COALESCE(jsonb_agg(t ORDER BY t), '[]'::jsonb)
    FROM (
        SELECT DISTINCT t
        FROM (
            SELECT jsonb_array_elements_text(COALESCE(old, '[]'::jsonb)) AS t
            UNION ALL
            SELECT unnest(ARRAY['search_documents', 'search_emails', 'search_images', 'get_source_details',
                                'query_bookings', 'query_statements', 'query_invoices', 'query_contracts',
                                'query_securities', 'query_documents'])
        ) u
        WHERE t NOT IN ('get_document_details', 'get_email_body')
    ) d;
$$ LANGUAGE sql;

UPDATE alice.role_templates
SET assistant_permissions = jsonb_set(assistant_permissions, '{tools_allowed}',
        pg_temp.proj128_tools(assistant_permissions->'tools_allowed'))
WHERE role = 'haushalt'
  AND NOT (COALESCE(assistant_permissions->'tools_allowed', '[]'::jsonb) ? '*');

UPDATE alice.permissions_assistant pa
SET tools_allowed = pg_temp.proj128_tools(pa.tools_allowed)
FROM alice.users u
WHERE u.id = pa.user_id
  AND u.role = 'haushalt'
  AND NOT (COALESCE(pa.tools_allowed, '[]'::jsonb) ? '*');
