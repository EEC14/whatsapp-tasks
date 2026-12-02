import argparse
import json
import logging

from whatsapp_tasks import ticktick_auth
from whatsapp_tasks.beeper import BeeperClient
from whatsapp_tasks.bot import CommandHandler, run_bot
from whatsapp_tasks.claude import ClaudeDrafter
from whatsapp_tasks.config import load_settings
from whatsapp_tasks.jev import JevFilter
from whatsapp_tasks.pipeline import Pipeline
from whatsapp_tasks.store import Store
from whatsapp_tasks.telegram import TelegramClient
from whatsapp_tasks.ticktick import TickTickClient


def main():
    parser = argparse.ArgumentParser(description="Turn WhatsApp messages into tasks")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("run", help="process new WhatsApp messages once")
    sub.add_parser("bot", help="listen for Telegram commands")
    sub.add_parser("list", help="print all tasks")
    sub.add_parser("telegram-chat-id", help="print the ID of the chat that messaged your bot")
    sub.add_parser("ticktick-auth", help="get a TickTick access token and save it in .env")
    sub.add_parser("ticktick-lists", help="print your TickTick lists and their IDs")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    settings = load_settings()
    telegram = TelegramClient(settings.telegram_token, settings.telegram_chat_id)

    if args.cmd == "telegram-chat-id":
        chats = {u["message"]["chat"]["id"] for u in telegram.get_updates(poll_seconds=0) if "message" in u}
        print("\n".join(map(str, chats)) or "No messages yet. Send your bot a message and retry.")
        return
    if args.cmd == "ticktick-auth":
        ticktick_auth.authorize(settings.ticktick_client_id, settings.ticktick_client_secret)
        return
    if args.cmd == "ticktick-lists":
        ticktick_auth.print_lists(settings.ticktick_token)
        return

    store = Store(settings.db_path)
    if args.cmd == "list":
        for t in store.list_all():
            print(f"#{t['id']} [{t['status']}] ({t['route']}; TickTick: {t['ticktick_sync_state']}) {t['title']}")
        return

    ticktick = TickTickClient(settings.ticktick_token, settings.ticktick_project_id)
    if args.cmd == "bot":
        run_bot(telegram, CommandHandler(store, ticktick, settings.telegram_chat_id))
        return

    pipeline = Pipeline(
        store=store,
        beeper=BeeperClient(settings.beeper_base_url, settings.beeper_token),
        task_filter=JevFilter(settings.typesafe_api_key, settings.jev_model, settings.jev_threshold),
        drafter=ClaudeDrafter.create(settings.anthropic_api_key, settings.claude_model),
        ticktick=ticktick,
        telegram=telegram,
    )
    print(json.dumps(pipeline.run_once(), indent=2))


if __name__ == "__main__":
    main()
