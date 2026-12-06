-- One-step Supabase registration for Animated Shader Lab (animated-shader).
insert into desk.projects (
  slug, owner_user_id, repo_owner, repo_name, default_branch, state, licence, title, summary, site_url,
  item_one, item_many, built_one, built_many, whole_name, site_label,
  capability_rung, ladder_enabled, max_bundle_bytes, max_bundle_files, max_asset_bytes, allowed_media_types
) values (
  'animated-shader', 'e53c0b64-5abe-4c63-acd7-8ec269f86ac7'::uuid, 'loopfunder', 'animated-shader', 'main', 'open', 'CC0-1.0',
  'Animated Shader Lab', 'Build one verified piece at a time for Animated Shader Lab.',
  'https://loopfunder.github.io/animated-shader/',
  'animated slot', 'animated slots', 'piece', 'pieces', 'animated 3D kit', 'Explore the animated 3D kit',
  2, true, 2097152, 4, 8388608, ARRAY['model/gltf-binary', 'model/gltf+json', 'model/vnd.usdz+zip', 'image/png', 'image/jpeg', 'image/webp', 'image/ktx2']::text[]
) on conflict (slug) do nothing;

insert into desk.work_items (project_id, item_id, title, brief, acceptance, slot_path, slot_kind, check_kind, points, agree, state, detail)
select id, 'a001', 'Animated Shader Lab Piece A001', 'Sculpt a textured PBR 3D asset for slot a001 and pass the 4-view Cycles Gauntlet.',
  'Pass local desk-check and the 4-view Cycles Gauntlet (200 to 14,000 tris, baked PBR maps, preset studio_dramatic).',
  'parts/a001', 'bundle', 'auto', 3, 1, 'open', '{"summary":"Sculpt a textured PBR 3D asset for slot a001 and pass the 4-view Cycles Gauntlet.","effort":"light","tier":"starter","measures":["200 to 14,000 tris","baked PBR maps","preset studio_dramatic"]}'::jsonb
from desk.projects where slug = 'animated-shader' on conflict (project_id, item_id) do nothing;
insert into desk.work_items (project_id, item_id, title, brief, acceptance, slot_path, slot_kind, check_kind, points, agree, state, detail)
select id, 'a002', 'Animated Shader Lab Piece A002', 'Sculpt a textured PBR 3D asset for slot a002 and pass the 4-view Cycles Gauntlet.',
  'Pass local desk-check and the 4-view Cycles Gauntlet (200 to 14,000 tris, baked PBR maps, preset studio_dramatic).',
  'parts/a002', 'bundle', 'auto', 3, 1, 'open', '{"summary":"Sculpt a textured PBR 3D asset for slot a002 and pass the 4-view Cycles Gauntlet.","effort":"light","tier":"starter","measures":["200 to 14,000 tris","baked PBR maps","preset studio_dramatic"]}'::jsonb
from desk.projects where slug = 'animated-shader' on conflict (project_id, item_id) do nothing;
insert into desk.work_items (project_id, item_id, title, brief, acceptance, slot_path, slot_kind, check_kind, points, agree, state, detail)
select id, 'a003', 'Animated Shader Lab Piece A003', 'Sculpt a textured PBR 3D asset for slot a003 and pass the 4-view Cycles Gauntlet.',
  'Pass local desk-check and the 4-view Cycles Gauntlet (200 to 14,000 tris, baked PBR maps, preset studio_dramatic).',
  'parts/a003', 'bundle', 'auto', 3, 1, 'open', '{"summary":"Sculpt a textured PBR 3D asset for slot a003 and pass the 4-view Cycles Gauntlet.","effort":"light","tier":"starter","measures":["200 to 14,000 tris","baked PBR maps","preset studio_dramatic"]}'::jsonb
from desk.projects where slug = 'animated-shader' on conflict (project_id, item_id) do nothing;
insert into desk.work_items (project_id, item_id, title, brief, acceptance, slot_path, slot_kind, check_kind, points, agree, state, detail)
select id, 'a004', 'Animated Shader Lab Piece A004', 'Sculpt a textured PBR 3D asset for slot a004 and pass the 4-view Cycles Gauntlet.',
  'Pass local desk-check and the 4-view Cycles Gauntlet (200 to 14,000 tris, baked PBR maps, preset studio_dramatic).',
  'parts/a004', 'bundle', 'auto', 3, 1, 'open', '{"summary":"Sculpt a textured PBR 3D asset for slot a004 and pass the 4-view Cycles Gauntlet.","effort":"light","tier":"starter","measures":["200 to 14,000 tris","baked PBR maps","preset studio_dramatic"]}'::jsonb
from desk.projects where slug = 'animated-shader' on conflict (project_id, item_id) do nothing;
insert into desk.work_items (project_id, item_id, title, brief, acceptance, slot_path, slot_kind, check_kind, points, agree, state, detail)
select id, 'a005', 'Animated Shader Lab Piece A005', 'Sculpt a textured PBR 3D asset for slot a005 and pass the 4-view Cycles Gauntlet.',
  'Pass local desk-check and the 4-view Cycles Gauntlet (200 to 14,000 tris, baked PBR maps, preset studio_dramatic).',
  'parts/a005', 'bundle', 'auto', 3, 1, 'open', '{"summary":"Sculpt a textured PBR 3D asset for slot a005 and pass the 4-view Cycles Gauntlet.","effort":"light","tier":"starter","measures":["200 to 14,000 tris","baked PBR maps","preset studio_dramatic"]}'::jsonb
from desk.projects where slug = 'animated-shader' on conflict (project_id, item_id) do nothing;
insert into desk.work_items (project_id, item_id, title, brief, acceptance, slot_path, slot_kind, check_kind, points, agree, state, detail)
select id, 'a006', 'Animated Shader Lab Piece A006', 'Sculpt a textured PBR 3D asset for slot a006 and pass the 4-view Cycles Gauntlet.',
  'Pass local desk-check and the 4-view Cycles Gauntlet (200 to 14,000 tris, baked PBR maps, preset studio_dramatic).',
  'parts/a006', 'bundle', 'auto', 3, 1, 'open', '{"summary":"Sculpt a textured PBR 3D asset for slot a006 and pass the 4-view Cycles Gauntlet.","effort":"light","tier":"starter","measures":["200 to 14,000 tris","baked PBR maps","preset studio_dramatic"]}'::jsonb
from desk.projects where slug = 'animated-shader' on conflict (project_id, item_id) do nothing;
insert into desk.work_items (project_id, item_id, title, brief, acceptance, slot_path, slot_kind, check_kind, points, agree, state, detail)
select id, 'a007', 'Animated Shader Lab Piece A007', 'Sculpt a textured PBR 3D asset for slot a007 and pass the 4-view Cycles Gauntlet.',
  'Pass local desk-check and the 4-view Cycles Gauntlet (200 to 14,000 tris, baked PBR maps, preset studio_dramatic).',
  'parts/a007', 'bundle', 'auto', 3, 1, 'open', '{"summary":"Sculpt a textured PBR 3D asset for slot a007 and pass the 4-view Cycles Gauntlet.","effort":"light","tier":"starter","measures":["200 to 14,000 tris","baked PBR maps","preset studio_dramatic"]}'::jsonb
from desk.projects where slug = 'animated-shader' on conflict (project_id, item_id) do nothing;
insert into desk.work_items (project_id, item_id, title, brief, acceptance, slot_path, slot_kind, check_kind, points, agree, state, detail)
select id, 'a008', 'Animated Shader Lab Piece A008', 'Sculpt a textured PBR 3D asset for slot a008 and pass the 4-view Cycles Gauntlet.',
  'Pass local desk-check and the 4-view Cycles Gauntlet (200 to 14,000 tris, baked PBR maps, preset studio_dramatic).',
  'parts/a008', 'bundle', 'auto', 3, 1, 'open', '{"summary":"Sculpt a textured PBR 3D asset for slot a008 and pass the 4-view Cycles Gauntlet.","effort":"light","tier":"starter","measures":["200 to 14,000 tris","baked PBR maps","preset studio_dramatic"]}'::jsonb
from desk.projects where slug = 'animated-shader' on conflict (project_id, item_id) do nothing;
insert into desk.work_items (project_id, item_id, title, brief, acceptance, slot_path, slot_kind, check_kind, points, agree, state, detail)
select id, 'a009', 'Animated Shader Lab Piece A009', 'Sculpt a textured PBR 3D asset for slot a009 and pass the 4-view Cycles Gauntlet.',
  'Pass local desk-check and the 4-view Cycles Gauntlet (5,000 to 40,000 tris, baked PBR maps, preset studio_dramatic).',
  'parts/a009', 'bundle', 'auto', 6, 1, 'open', '{"summary":"Sculpt a textured PBR 3D asset for slot a009 and pass the 4-view Cycles Gauntlet.","effort":"standard","tier":"standard","measures":["5,000 to 40,000 tris","baked PBR maps","preset studio_dramatic"]}'::jsonb
from desk.projects where slug = 'animated-shader' on conflict (project_id, item_id) do nothing;
insert into desk.work_items (project_id, item_id, title, brief, acceptance, slot_path, slot_kind, check_kind, points, agree, state, detail)
select id, 'a010', 'Animated Shader Lab Piece A010', 'Sculpt a textured PBR 3D asset for slot a010 and pass the 4-view Cycles Gauntlet.',
  'Pass local desk-check and the 4-view Cycles Gauntlet (5,000 to 40,000 tris, baked PBR maps, preset studio_dramatic).',
  'parts/a010', 'bundle', 'auto', 6, 1, 'open', '{"summary":"Sculpt a textured PBR 3D asset for slot a010 and pass the 4-view Cycles Gauntlet.","effort":"standard","tier":"standard","measures":["5,000 to 40,000 tris","baked PBR maps","preset studio_dramatic"]}'::jsonb
from desk.projects where slug = 'animated-shader' on conflict (project_id, item_id) do nothing;
insert into desk.work_items (project_id, item_id, title, brief, acceptance, slot_path, slot_kind, check_kind, points, agree, state, detail)
select id, 'a011', 'Animated Shader Lab Piece A011', 'Sculpt a textured PBR 3D asset for slot a011 and pass the 4-view Cycles Gauntlet.',
  'Pass local desk-check and the 4-view Cycles Gauntlet (5,000 to 40,000 tris, baked PBR maps, preset studio_dramatic).',
  'parts/a011', 'bundle', 'auto', 6, 1, 'open', '{"summary":"Sculpt a textured PBR 3D asset for slot a011 and pass the 4-view Cycles Gauntlet.","effort":"standard","tier":"standard","measures":["5,000 to 40,000 tris","baked PBR maps","preset studio_dramatic"]}'::jsonb
from desk.projects where slug = 'animated-shader' on conflict (project_id, item_id) do nothing;
insert into desk.work_items (project_id, item_id, title, brief, acceptance, slot_path, slot_kind, check_kind, points, agree, state, detail)
select id, 'a012', 'Animated Shader Lab Piece A012', 'Sculpt a textured PBR 3D asset for slot a012 and pass the 4-view Cycles Gauntlet.',
  'Pass local desk-check and the 4-view Cycles Gauntlet (5,000 to 40,000 tris, baked PBR maps, preset studio_dramatic).',
  'parts/a012', 'bundle', 'auto', 6, 1, 'open', '{"summary":"Sculpt a textured PBR 3D asset for slot a012 and pass the 4-view Cycles Gauntlet.","effort":"standard","tier":"standard","measures":["5,000 to 40,000 tris","baked PBR maps","preset studio_dramatic"]}'::jsonb
from desk.projects where slug = 'animated-shader' on conflict (project_id, item_id) do nothing;
insert into desk.work_items (project_id, item_id, title, brief, acceptance, slot_path, slot_kind, check_kind, points, agree, state, detail)
select id, 'a013', 'Animated Shader Lab Piece A013', 'Sculpt a textured PBR 3D asset for slot a013 and pass the 4-view Cycles Gauntlet.',
  'Pass local desk-check and the 4-view Cycles Gauntlet (5,000 to 40,000 tris, baked PBR maps, preset studio_dramatic).',
  'parts/a013', 'bundle', 'auto', 6, 1, 'open', '{"summary":"Sculpt a textured PBR 3D asset for slot a013 and pass the 4-view Cycles Gauntlet.","effort":"standard","tier":"standard","measures":["5,000 to 40,000 tris","baked PBR maps","preset studio_dramatic"]}'::jsonb
from desk.projects where slug = 'animated-shader' on conflict (project_id, item_id) do nothing;
insert into desk.work_items (project_id, item_id, title, brief, acceptance, slot_path, slot_kind, check_kind, points, agree, state, detail)
select id, 'a014', 'Animated Shader Lab Piece A014', 'Sculpt a textured PBR 3D asset for slot a014 and pass the 4-view Cycles Gauntlet.',
  'Pass local desk-check and the 4-view Cycles Gauntlet (5,000 to 40,000 tris, baked PBR maps, preset studio_dramatic).',
  'parts/a014', 'bundle', 'auto', 6, 1, 'open', '{"summary":"Sculpt a textured PBR 3D asset for slot a014 and pass the 4-view Cycles Gauntlet.","effort":"standard","tier":"standard","measures":["5,000 to 40,000 tris","baked PBR maps","preset studio_dramatic"]}'::jsonb
from desk.projects where slug = 'animated-shader' on conflict (project_id, item_id) do nothing;
insert into desk.work_items (project_id, item_id, title, brief, acceptance, slot_path, slot_kind, check_kind, points, agree, state, detail)
select id, 'a015', 'Animated Shader Lab Piece A015', 'Sculpt a textured PBR 3D asset for slot a015 and pass the 4-view Cycles Gauntlet.',
  'Pass local desk-check and the 4-view Cycles Gauntlet (5,000 to 40,000 tris, baked PBR maps, preset studio_dramatic).',
  'parts/a015', 'bundle', 'auto', 6, 1, 'open', '{"summary":"Sculpt a textured PBR 3D asset for slot a015 and pass the 4-view Cycles Gauntlet.","effort":"standard","tier":"standard","measures":["5,000 to 40,000 tris","baked PBR maps","preset studio_dramatic"]}'::jsonb
from desk.projects where slug = 'animated-shader' on conflict (project_id, item_id) do nothing;
insert into desk.work_items (project_id, item_id, title, brief, acceptance, slot_path, slot_kind, check_kind, points, agree, state, detail)
select id, 'a016', 'Animated Shader Lab Piece A016', 'Sculpt a textured PBR 3D asset for slot a016 and pass the 4-view Cycles Gauntlet.',
  'Pass local desk-check and the 4-view Cycles Gauntlet (5,000 to 40,000 tris, baked PBR maps, preset studio_dramatic).',
  'parts/a016', 'bundle', 'auto', 6, 1, 'open', '{"summary":"Sculpt a textured PBR 3D asset for slot a016 and pass the 4-view Cycles Gauntlet.","effort":"standard","tier":"standard","measures":["5,000 to 40,000 tris","baked PBR maps","preset studio_dramatic"]}'::jsonb
from desk.projects where slug = 'animated-shader' on conflict (project_id, item_id) do nothing;
insert into desk.work_items (project_id, item_id, title, brief, acceptance, slot_path, slot_kind, check_kind, points, agree, state, detail)
select id, 'a017', 'Animated Shader Lab Piece A017', 'Sculpt a textured PBR 3D asset for slot a017 and pass the 4-view Cycles Gauntlet.',
  'Pass local desk-check and the 4-view Cycles Gauntlet (9,000 to 40,000 tris, baked PBR maps, preset studio_dramatic).',
  'parts/a017', 'bundle', 'auto', 12, 1, 'open', '{"summary":"Sculpt a textured PBR 3D asset for slot a017 and pass the 4-view Cycles Gauntlet.","effort":"heavy","tier":"hero","measures":["9,000 to 40,000 tris","baked PBR maps","preset studio_dramatic"]}'::jsonb
from desk.projects where slug = 'animated-shader' on conflict (project_id, item_id) do nothing;
insert into desk.work_items (project_id, item_id, title, brief, acceptance, slot_path, slot_kind, check_kind, points, agree, state, detail)
select id, 'a018', 'Animated Shader Lab Piece A018', 'Sculpt a textured PBR 3D asset for slot a018 and pass the 4-view Cycles Gauntlet.',
  'Pass local desk-check and the 4-view Cycles Gauntlet (9,000 to 40,000 tris, baked PBR maps, preset studio_dramatic).',
  'parts/a018', 'bundle', 'auto', 12, 1, 'open', '{"summary":"Sculpt a textured PBR 3D asset for slot a018 and pass the 4-view Cycles Gauntlet.","effort":"heavy","tier":"hero","measures":["9,000 to 40,000 tris","baked PBR maps","preset studio_dramatic"]}'::jsonb
from desk.projects where slug = 'animated-shader' on conflict (project_id, item_id) do nothing;
insert into desk.work_items (project_id, item_id, title, brief, acceptance, slot_path, slot_kind, check_kind, points, agree, state, detail)
select id, 'a019', 'Animated Shader Lab Piece A019', 'Sculpt a textured PBR 3D asset for slot a019 and pass the 4-view Cycles Gauntlet.',
  'Pass local desk-check and the 4-view Cycles Gauntlet (9,000 to 40,000 tris, baked PBR maps, preset studio_dramatic).',
  'parts/a019', 'bundle', 'auto', 12, 1, 'open', '{"summary":"Sculpt a textured PBR 3D asset for slot a019 and pass the 4-view Cycles Gauntlet.","effort":"heavy","tier":"hero","measures":["9,000 to 40,000 tris","baked PBR maps","preset studio_dramatic"]}'::jsonb
from desk.projects where slug = 'animated-shader' on conflict (project_id, item_id) do nothing;
insert into desk.work_items (project_id, item_id, title, brief, acceptance, slot_path, slot_kind, check_kind, points, agree, state, detail)
select id, 'a020', 'Animated Shader Lab Piece A020', 'Sculpt a textured PBR 3D asset for slot a020 and pass the 4-view Cycles Gauntlet.',
  'Pass local desk-check and the 4-view Cycles Gauntlet (9,000 to 40,000 tris, baked PBR maps, preset studio_dramatic).',
  'parts/a020', 'bundle', 'auto', 12, 1, 'open', '{"summary":"Sculpt a textured PBR 3D asset for slot a020 and pass the 4-view Cycles Gauntlet.","effort":"heavy","tier":"hero","measures":["9,000 to 40,000 tris","baked PBR maps","preset studio_dramatic"]}'::jsonb
from desk.projects where slug = 'animated-shader' on conflict (project_id, item_id) do nothing;
