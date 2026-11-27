-- Product questions about doubt solving, answered in SQL.
-- Works in Supabase (Postgres). Run locally without Supabase: python run_sql.py

-- Q1. Which chapters generate the most doubts? (where should content/teachers focus)
select subject, chapter, count(*) as doubts
from doubts
where subject <> 'Not academic'
group by subject, chapter
order by doubts desc
limit 10;

-- Q2. How fast do we reply, by doubt type? (median and slowest 10%)
select doubt_type,
       count(*)                                                                   as doubts,
       round(percentile_cont(0.5) within group (order by first_response_minutes)) as median_min,
       round(percentile_cont(0.9) within group (order by first_response_minutes)) as p90_min,
       round(100.0 * avg(case when resolved then 1 else 0 end), 1)                as resolved_pct
from doubts
group by doubt_type
order by median_min desc;

-- Q3. Do night-time doubts wait longer? (22:00 - 06:00)
select case when extract(hour from created_at) >= 22 or extract(hour from created_at) < 6
            then 'Night (10pm-6am)' else 'Day' end                                 as slot,
       count(*)                                                                    as doubts,
       round(percentile_cont(0.5) within group (order by first_response_minutes))  as median_min,
       round(avg(rating), 2)                                                       as avg_rating
from doubts
group by 1;

-- Q4. Are Hinglish doubts treated differently?
select language,
       count(*)                                                                    as doubts,
       round(100.0 * count(*) / sum(count(*)) over (), 1)                          as share_pct,
       round(percentile_cont(0.5) within group (order by first_response_minutes))  as median_min,
       round(avg(rating), 2)                                                       as avg_rating
from doubts
group by language;

-- Q5. How does reply speed affect the student's rating?
select case when first_response_minutes < 30  then '1. under 30 min'
            when first_response_minutes < 60  then '2. 30-60 min'
            when first_response_minutes < 120 then '3. 1-2 hours'
            else '4. over 2 hours' end                                             as reply_time,
       count(rating)                                                               as rated_doubts,
       round(avg(rating), 2)                                                       as avg_rating
from doubts
group by 1
order by 1;

-- Q6. What share of load could an AI tutor take off teachers?
select route_to,
       count(*)                                                                    as doubts,
       round(100.0 * count(*) / sum(count(*)) over (), 1)                          as share_pct
from doubts
group by route_to
order by doubts desc;

-- Q7. Weekly trend
select date_trunc('week', created_at)::date                                        as week,
       count(*)                                                                    as doubts,
       round(100.0 * avg(case when resolved then 1 else 0 end), 1)                 as resolved_pct
from doubts
group by 1
order by 1;

-- Q8. Students who ask the most (candidates for mentorship / power users)
select student_id, count(*) as doubts, round(avg(rating), 2) as avg_rating
from doubts
group by student_id
having count(*) >= 8
order by doubts desc;
