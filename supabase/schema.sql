-- Run in Supabase: Dashboard -> SQL Editor -> New query -> paste -> Run.
-- Then: Table Editor -> doubts -> Insert -> Import data from CSV -> data/doubts_classified.csv

create table if not exists doubts (
  doubt_id               text primary key,
  created_at             timestamp not null,
  student_id             text not null,
  batch                  text,
  channel                text,
  doubt_text             text not null,
  first_response_minutes integer,
  resolved               boolean,
  rating                 integer check (rating between 1 and 5),
  -- AI tags written by classify.py
  subject                text,
  chapter                text,
  doubt_type             text,
  difficulty             text,
  language               text,
  route_to               text,
  summary                text,
  ai_status              text,
  ai_model               text
);

create index if not exists doubts_created_at_idx on doubts (created_at);
create index if not exists doubts_chapter_idx on doubts (chapter);

-- A view the team can query directly (or connect to Google Sheets / Looker Studio)
create or replace view doubt_daily_summary as
select
  date_trunc('day', created_at)::date                        as day,
  count(*)                                                   as doubts,
  round(avg(first_response_minutes))                         as avg_first_response_min,
  round(100.0 * avg(case when resolved then 1 else 0 end), 1) as resolved_pct,
  round(avg(rating), 2)                                      as avg_rating
from doubts
group by 1
order by 1;
