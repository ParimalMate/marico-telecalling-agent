"""Talk to the agent in the terminal. You play the retailer.

    .venv/bin/python -m app.chat R003            # call Friends Provisions
    .venv/bin/python -m app.chat R003 --quiet    # hide the tool calls

Type what the retailer says. Your first line is what they say when they pick
up the phone (just press Enter for "Hello?").
Commands:  /order  show the current order   /quit  hang up

Which model is used is set in the project's .env file (see app/config.py).
Check the setup first with:  .venv/bin/python -m app.llm
"""
import sys

from app import config, llm
from app.agent import SalesAgent
from app.db import connect

DIM, BOLD, RED, GREEN, RESET = "\033[2m", "\033[1m", "\033[31m", "\033[32m", "\033[0m"


def show_tools(turn):
    for e in turn.tool_events:
        mark = f"{GREEN}ok{RESET}" if e.result["ok"] else f"{RED}REFUSED{RESET}"
        args = ", ".join(f"{k}={v!r}" for k, v in e.args.items())
        detail = "" if e.result["ok"] else f" - {e.result['error']}"
        print(f"{DIM}   [tool] {e.name}({args}) -> {RESET}{mark}{DIM}{detail}{RESET}")


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return
    retailer_id, quiet = sys.argv[1].upper(), "--quiet" in sys.argv
    conn = connect()
    try:
        agent = SalesAgent(conn, retailer_id)
    except PermissionError as e:
        print(f"{RED}Not calling: {e}{RESET}")
        return
    except llm.LLMSetupError as e:
        print(f"{RED}Setup problem: {e}{RESET}")
        return
    p = agent.session.profile
    print(f"{BOLD}Calling {p['retailer_name']} ({retailer_id}), {p['city']} - preferred language "
          f"{p['preferred_language']}{RESET}\n{DIM}Model: {config.LLM_PROVIDER} / {config.LLM_MODEL}. You are the retailer. /order shows the order, /quit hangs up.{RESET}\n")

    line = input("Retailer picks up: ").strip() or "Hello?"
    while True:
        if line == "/quit":
            if not agent.session.ended:
                agent.session.end_call("NO_ORDER", "Retailer hung up.")
            break
        if line == "/order":
            print(f"{DIM}   {agent.session.lines or 'empty'}  (read back: {agent.session.read_back_of is not None}, "
                  f"order id: {agent.session.order_id}){RESET}")
        else:
            try:
                turn = agent.respond(line)
            except Exception as e:  # noqa: BLE001 - readable message for setup/network problems
                msg = llm.friendly_error(e)
                if msg is None:
                    raise
                print(f"{RED}{msg}{RESET}")
                return
            if not quiet:
                show_tools(turn)
            print(f"{BOLD}Agent:{RESET} {turn.reply}")
            if agent.session.ended:
                break
        line = input("Retailer: ").strip()

    s = agent.session
    print(f"\n{BOLD}Call ended: {s.outcome}{RESET}" + (f"  order {s.order_id}" if s.order_id else ""))
    tokens = sum(u.input_tokens + u.output_tokens for u in agent.usage)
    cached = sum(u.cached_tokens for u in agent.usage)
    print(f"{DIM}{len(agent.usage)} model calls, {tokens:,} tokens (+{cached:,} read from cache){RESET}")


if __name__ == "__main__":
    main()
