import argparse
import json
import logging
import time

from bot import CommandHandler
from beeper import BeeperClient
from config import load_env, load_settings
from pipeline import Pipeline
from store import Store
from telegram import TelegramClient
from ticktick import TickTickClient
from verifier import load_object, load_verifier
from worker import NoWorker


def build(settings):
    store = Store(settings.db_path)
    telegram = TelegramClient(settings.telegram_token, settings.telegram_chat_id)
    ticktick = TickTickClient(settings.ticktick_token, settings.ticktick_project_id)
    pipeline = Pipeline(
        store=store,
        beeper=BeeperClient(settings.beeper_base_url, settings.beeper_token, settings.beeper_messages_path),
        verifier=load_verifier(settings.verifier_adapter),
        worker=load_object(settings.worker_adapter, NoWorker),
        ticktick=ticktick,
        telegram=telegram,
        threshold=settings.agent_threshold,
        extractor=load_object(settings.extractor_adapter, lambda: None),
    )
    handler = CommandHandler(store, ticktick, settings.telegram_chat_id)
    return store, pipeline, telegram, handler


def run_bot(telegram, handler):
    saved_offset = handler.store.get_metadata("telegram_update_offset")
    offset = int(saved_offset) if saved_offset is not None else None
    while True:
        try:
            updates = telegram.get_updates(offset)
        except Exception as exc:
            logging.warning("getUpdates failed: %s", exc)
            time.sleep(5)
            continue
        for update in updates:
            next_offset = update["update_id"] + 1
            try:
                msg = update.get("message") or {}
                text = msg.get("text")
                if text:
                    reply = handler.handle(msg.get("chat", {}).get("id"), text)
                    if reply:
                        try:
                            telegram.send(reply)
                        except Exception as exc:
                            logging.warning("Telegram reply failed: %s", exc)
                # Persist even non-text updates, otherwise getUpdates will replay them forever.
                handler.store.set_metadata("telegram_update_offset", str(next_offset))
                offset = next_offset
            except Exception:
                logging.exception("Failed to process Telegram update %s; will retry", update.get("update_id"))
                break


def main():
    parser = argparse.ArgumentParser(description="WhatsApp to task pipeline")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("run", help="ingest WhatsApp messages once (schedule with cron)")
    sub.add_parser("bot", help="listen for Telegram commands")
    sub.add_parser("list", help="print all tasks from the database")
    args = parser.parse_args()

    load_env()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    store, pipeline, telegram, handler = build(load_settings())

    if args.cmd == "run":
        print(json.dumps(pipeline.run_once(), indent=2))
    elif args.cmd == "bot":
        run_bot(telegram, handler)
    elif args.cmd == "list":
        for t in store.list_all():
            print(f"#{t['id']} [{t['status']}] ({t['route']}; TickTick: {t['ticktick_sync_state']}) {t['title']}")


if __name__ == "__main__":
    main()
