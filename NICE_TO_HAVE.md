# Nice to have

## Backlog

| id | level | area | finding | evidence | from |
|---|---|---|---|---|---|
| n1 | S4 | observer | Add rich Antigravity trajectory token breakdown from step logs when present | `plugin/lib/agentik_harness/band.py` | sitting 2026-12-05-1 |
| n2 | S4 | status | Surface `successor_cid`, `written_unspawned`, and the fallback launch line in the suite `status` Antigravity row (today only the statusline, PreInvocation banner, and observer show them) | `plugin/lib/agentik_suite/status_screen.py` `antigravity_part` | cx1 review |
| n7 | S4 | `plugin/lib/agentik_harness/exec_run.py:391-396` | A prompt that starts with `-` goes as `auggie --print -x --help` with no `--` before it, so `auggie` may read it as an option (untested; claude and agy build argv alike). Fix: `--` before the prompt if `auggie` accepts it | exec_run.py:391-396; review of au1a-auggie-exec, round 1 N5 | 2026-12-09, au1a-auggie-exec |
| n9 | S4 | `plugin/lib/agentik_harness/exec_run.py:578` | `--host auggie --lane api` is refused, but `--host agy --lane api` silently runs on the api lane (rc 0, `host: api`); the two hosts differ, and R1 asks for the auggie behaviour. Decide whether agy should refuse too | exec_run.py:578; review of au1a-auggie-exec, round 1 N7 | 2026-12-09, au1a-auggie-exec |
| n12 | S4 | `plugin/lib/agentik_harness/cli.py:170-172,489` | `--json help tasks` is refused with `fix agentik harness tasks --json --help`: it runs, but the user's `help` form is not echoed. Fix: render `agentik harness help tasks` for the `help` form, or leave | cli.py:170-172,489; review of mh1b-harness-aliases, round 2 N2 | 2026-12-09, mh1b-harness-aliases |
| n13 | S4 | `plugin/lib/agentik_harness/cli.py:424-430` | `_first_positional` (unchanged by the slice) stops at `--`, so `-- tasks x` is not routed to the alias and the door refuses `tasks is not a verb or a tool`, exit 2, as at base. Fix: none unless `--` before a verb is meant to work | cli.py:424-430; review of mh1b-harness-aliases, round 2 N3 | 2026-12-09, mh1b-harness-aliases |
| n16 | S4 | `plugin/lib/agentik_harness/conversations_client.py` `call_conversation_service` | A malformed `ANTIGRAVITY_LS_ADDRESS` (`[::1`) raises `ValueError: Invalid IPv6 URL` from `urllib.request.Request`, built outside the `try`, so respawn and spawn print a traceback. Fix: build the request inside the `try` | conversations_client.py `call_conversation_service`; review 2 of cx1-ephemeral-respawn, F5 | 2026-12-10, hw2-harness-wish |
