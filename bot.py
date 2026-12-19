import os
import random
import asyncio
from aiohttp import web
from telethon import TelegramClient, events
from telethon.sessions import StringSession
from telethon.errors import FloodWaitError

API_ID = int(os.environ.get("API_ID", 0))
API_HASH = os.environ.get("API_HASH", "")
SESSION = os.environ.get("SESSION", "")
PORT = int(os.environ.get("PORT", 10000))

client = TelegramClient(StringSession(SESSION), API_ID, API_HASH)

ME_ID = None
saved_stickers = []
active_tasks = {}
global_interval = 60  # Default 1 minute (60 seconds)


async def send_reply(event, text):
    """Saved Messages me reply rakhega, group me 3 sec baad delete kar dega."""
    await event.edit(text)
    if event.chat_id != ME_ID:
        await asyncio.sleep(3)
        await event.delete()


async def resolve_chat_id(target_str):
    """Group ID ya @username ko chat_id me convert karta hai."""
    target_str = target_str.strip()
    try:
        return int(target_str)
    except ValueError:
        entity = await client.get_entity(target_str)
        return entity.id


async def sticker_loop(chat_id):
    last_sticker_id = None
    try:
        while True:
            if not saved_stickers:
                await asyncio.sleep(10)
                continue

            # Lagatar same sticker repeat na ho (agar 1 se zyada stickers hain)
            if len(saved_stickers) > 1:
                choices = [s for s in saved_stickers if s.id != last_sticker_id]
                sticker = random.choice(choices)
            else:
                sticker = saved_stickers[0]

            last_sticker_id = sticker.id

            try:
                await client.send_file(chat_id, sticker)
            except FloodWaitError as e:
                await asyncio.sleep(e.seconds + 5)
            except Exception as e:
                print(f"Error in {chat_id}: {e}")
                await asyncio.sleep(15)

            await asyncio.sleep(global_interval)
    except asyncio.CancelledError:
        pass


@client.on(events.NewMessage(outgoing=True, pattern=r"^\.addsticker$"))
async def add_sticker(event):
    reply = await event.get_reply_message()
    if not reply or not reply.sticker:
        await send_reply(event, "Kisi sticker par reply karke `.addsticker` likhein.")
        return

    if any(s.id == reply.sticker.id for s in saved_stickers):
        await send_reply(event, f"Ye sticker pehle se added hai. Total: {len(saved_stickers)}")
        return

    saved_stickers.append(reply.sticker)
    await send_reply(event, f"Sticker add ho gaya! Total stickers: {len(saved_stickers)}")


@client.on(events.NewMessage(outgoing=True, pattern=r"^\.clearstickers$"))
async def clear_stickers(event):
    saved_stickers.clear()
    await send_reply(event, "Saare saved stickers clear ho gaye.")


@client.on(events.NewMessage(outgoing=True, pattern=r"^\.settime\s+(\d+)$"))
async def set_time(event):
    global global_interval
    sec = int(event.pattern_match.group(1))
    if sec < 15:
        await send_reply(event, "ID safety ke liye kam se kam 15 seconds rakhein (recommended: 60).")
        return

    global_interval = sec
    await send_reply(event, f"Timer update ho gaya! Ab har {global_interval} seconds me sticker jayega.")


@client.on(events.NewMessage(outgoing=True, pattern=r"^\.listgroups$"))
async def list_groups(event):
    lines = ["**Aapke Recent Groups (ID copy karein):**\n"]
    count = 0
    async for dialog in client.iter_dialogs(limit=40):
        if dialog.is_group:
            lines.append(f"- {dialog.name}: `{dialog.id}`")
            count += 1
            if count >= 15:
                break

    if count == 0:
        await send_reply(event, "Koi group nahi mila.")
    else:
        await send_reply(event, "\n".join(lines))


@client.on(events.NewMessage(outgoing=True, pattern=r"^\.startrank(?:\s+(.+))?$"))
async def start_rank(event):
    if not saved_stickers:
        await send_reply(event, "Pehle Saved Messages me stickers par reply karke `.addsticker` se add karein.")
        return

    arg = event.pattern_match.group(1)
    if arg:
        try:
            chat_id = await resolve_chat_id(arg)
        except Exception:
            await send_reply(event, "Group nahi mila. Sahi Group ID ya @username daalein (`.listgroups` check karein).")
            return
    else:
        if event.chat_id == ME_ID:
            await send_reply(event, "Saved Messages se start karne ke liye group ID daalein:\n`.startrank -1001234567890`")
            return
        chat_id = event.chat_id

    if chat_id in active_tasks and not active_tasks[chat_id].done():
        active_tasks[chat_id].cancel()

    active_tasks[chat_id] = asyncio.create_task(sticker_loop(chat_id))
    await send_reply(event, f"24/7 Sticker automation start ho gaya!\nGroup: `{chat_id}`\nTimer: {global_interval} sec")


@client.on(events.NewMessage(outgoing=True, pattern=r"^\.stoprank(?:\s+(.+))?$"))
async def stop_rank(event):
    arg = event.pattern_match.group(1)

    if arg:
        if arg.strip().lower() == "all":
            for cid, task in list(active_tasks.items()):
                if not task.done():
                    task.cancel()
            active_tasks.clear()
            await send_reply(event, "Saare groups ka sticker automation band kar diya gaya.")
            return

        try:
            chat_id = await resolve_chat_id(arg)
        except Exception:
            await send_reply(event, "Sahi Group ID ya @username daalein.")
            return
    else:
        chat_id = event.chat_id

    task = active_tasks.pop(chat_id, None)
    if task and not task.done():
        task.cancel()
        await send_reply(event, f"Group `{chat_id}` ka automation band kar diya gaya.")
    else:
        await send_reply(event, "Is chat me automation nahi chal raha. Sab band karne ke liye `.stoprank all` likhein.")


@client.on(events.NewMessage(outgoing=True, pattern=r"^\.rankstatus$"))
async def rank_status(event):
    active_ids = [str(cid) for cid, t in active_tasks.items() if not t.done()]
    groups_text = ", ".join(active_ids) if active_ids else "None"
    msg = (
        f"**Sticker Rank Status**\n"
        f"- Saved stickers: {len(saved_stickers)}\n"
        f"- Timer: {global_interval} sec\n"
        f"- Active groups: `{groups_text}`"
    )
    await send_reply(event, msg)


async def health_check(request):
    return web.Response(text="Running")


async def start_web_server():
    app = web.Application()
    app.router.add_get("/", health_check)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", PORT)
    await site.start()


async def main():
    global ME_ID
    await start_web_server()
    await client.start()
    me = await client.get_me()
    ME_ID = me.id
    print("24/7 Sticker Rank Bot Started!")
    await client.run_until_disconnected()


if __name__ == "__main__":
    client.loop.run_until_complete(main())
