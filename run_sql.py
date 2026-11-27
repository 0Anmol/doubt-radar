"""Run supabase/analysis.sql locally with DuckDB (same SQL as Supabase/Postgres) and save results.

Writes reports/sql_results.md, and one CSV per query in reports/ for Google Sheets.
"""
import re

import duckdb

from load import load_doubts


def connect(rows):
    """Load the doubts into an in-memory DuckDB table with proper column types."""
    con = duckdb.connect()
    cols = list(rows[0].keys())
    con.execute("create table doubts_txt (" + ", ".join(f'"{c}" varchar' for c in cols) + ")")
    con.executemany(f"insert into doubts_txt values ({', '.join('?' * len(cols))})", [[r[c] for c in cols] for r in rows])
    con.execute("""
        create table doubts as
        select * replace (
            cast(created_at as timestamp) as created_at,
            cast(first_response_minutes as integer) as first_response_minutes,
            cast(resolved as boolean) as resolved,
            cast(nullif(rating, '') as integer) as rating)
        from doubts_txt""")
    return con


def run_queries(rows):
    """Returns [{title, sql, columns, rows}] for every query in analysis.sql."""
    con = connect(rows)
    sql = open("supabase/analysis.sql", encoding="utf-8").read()
    results = []
    for title, query in re.findall(r"-- (Q\d+\. .+?)\n(.*?);", sql, re.S):
        res = con.execute(query)
        names = [d[0] for d in res.description]
        data = [[v if isinstance(v, (int, float)) or v is None else str(v) for v in row] for row in res.fetchall()]
        results.append({"title": title, "sql": query.strip(), "columns": names, "rows": data})
        con.execute(f"copy ({query}) to 'reports/{title.split('.')[0].lower()}.csv' (header)")
    return results


if __name__ == "__main__":
    rows, source = load_doubts()
    results = run_queries(rows)
    out = [f"# SQL results ({'AI tags' if source == 'ai' else 'sample labels'}, {len(rows)} doubts)\n"]
    for q in results:
        out.append(f"## {q['title']}\n\n| " + " | ".join(q["columns"]) + " |\n|" + "---|" * len(q["columns"]))
        out += ["| " + " | ".join(str(v) for v in row) + " |" for row in q["rows"]]
        out.append("")
        print(f"\n{q['title']}")
        for row in q["rows"]:
            print("  ", dict(zip(q["columns"], row)))
    open("reports/sql_results.md", "w", encoding="utf-8").write("\n".join(out))
    print("\nSaved reports/sql_results.md and reports/q*.csv")
