import os
from unittest import runner
import discord
from datetime import datetime
from aiohttp import web
from dotenv import load_dotenv

load_dotenv()

TOKEN = os.getenv("DISCORD_TOKEN")
NOTIFY_CHANNEL_ID = 1512091743837880572

WORK_VC_ID = 1502912484514988122

intents = discord.Intents.default()
intents.members = True
intents.voice_states = True

client = discord.Client(intents=intents)

active_workers = set()
work_start_times = {}
user_results = {}


def make_mention(user_id, user_name):
    if user_id:
        return f"<@{user_id}>"
    return user_name or "誰か"

def format_time(seconds):
    seconds = int(seconds)

    hours = seconds // 3600
    minutes = (seconds % 3600) // 60
    secs = seconds % 60

    if hours > 0:
        return f"{hours}時間{minutes}分"

    if minutes > 0:
        return f"{minutes}分{secs}秒"

    return f"{secs}秒"


async def handle_event(request):
    data = await request.json()

    event = data.get("event")
    user_name = data.get("user_name", "誰か")
    user_id = data.get("user_id")
    try:
        user_id_int = int(user_id)
    except (ValueError, TypeError):
        user_id_int = None
    app_name = data.get("app_name", "何か")

    user_mention = make_mention(user_id, user_name)

    channel = client.get_channel(NOTIFY_CHANNEL_ID)

    if channel is not None:

        if user_id_int not in active_workers:
            return web.json_response({
                "status": "ignored",
                "reason": "user_not_in_work_vc"
            })

        if event == "work_app_started":
            await channel.send(
                f"🗿 {user_mention} が {app_name} を起動しました\n"
                f"作業開始だ！"
                f"\n━━━━━━━━━━━━━━━━━━━━"
            )

        elif event == "work_app_closed":
            await channel.send(
                f"🛑 {user_mention} が {app_name} を終了しました"
                f"\n━━━━━━━━━━━━━━━━━━━━"
            )

        elif event == "distraction_started":
            await channel.send(
                f"🚨 {user_mention} が {app_name} を開きました\n"
                f"作業に戻れ"
                f"\n━━━━━━━━━━━━━━━━━━━━"
            )

        elif event == "distraction_closed":
            elapsed_seconds = data.get("elapsed_seconds", 0)

            await channel.send(
                f"🫡 {user_mention} おかえり\n"
                f"{app_name}滞在時間：{format_time(elapsed_seconds)}"
                f"\n━━━━━━━━━━━━━━━━━━━━"
            )

        elif event == "distraction_warning":
            elapsed_seconds = data.get("elapsed_seconds", 0)

            await channel.send(
                f"🔔 {user_mention} がまだ {app_name} を開いています\n"
                f"累積時間：{format_time(elapsed_seconds)}\n"
                f"作業に戻れ"
                f"\n━━━━━━━━━━━━━━━━━━━━"
            )

        elif event == "work_result":
            results = data.get("results", {})
            distractions = data.get("distractions", {})

            if user_id_int not in user_results:
                user_results[user_id_int] = {
                    "work": {},
                    "distractions": {}
                }

            if "work" not in user_results[user_id_int]:
                user_results[user_id_int]["work"] = {}

            if "distractions" not in user_results[user_id_int]:
                user_results[user_id_int]["distractions"] = {}

            for app_name, seconds in results.items():
                if seconds <= 0:
                    continue

                if app_name not in user_results[user_id_int]["work"]:
                    user_results[user_id_int]["work"][app_name] = 0

                user_results[user_id_int]["work"][app_name] += seconds

            for app_name, seconds in distractions.items():
                if seconds <= 0:
                    continue

                if app_name not in user_results[user_id_int]["distractions"]:
                    user_results[user_id_int]["distractions"][app_name] = 0

                user_results[user_id_int]["distractions"][app_name] += seconds

        else:
            await channel.send(
                f"📡 未知のイベントを受信しました\n"
                f"{event}"
                f"\n━━━━━━━━━━━━━━━━━━━━"
            )

    return web.json_response({"status": "ok"})

async def handle_status(request):
    user_id = request.query.get("user_id")

    try:
        user_id_int = int(user_id)
    except (ValueError, TypeError):
        return web.json_response({
            "monitoring": False
        })

    return web.json_response({
        "monitoring": user_id_int in active_workers
    })

async def start_web_server():
    app = web.Application()
    app.router.add_post("/event", handle_event)
    app.router.add_get("/status", handle_status)

    runner = web.AppRunner(app)
    await runner.setup()

    port = int(os.environ.get("PORT", 8080))

    site = web.TCPSite(
        runner,
        "0.0.0.0",
        port
    )
    await site.start()

    print("HTTPサーバー起動")


@client.event
async def on_ready():
    print(f"Discordログイン成功: {client.user}")

    if not hasattr(client, "web_server_started"):
        client.web_server_started = True
        await start_web_server()

@client.event
async def on_voice_state_update(member, before, after):
    if member.bot:
        return

    channel = client.get_channel(NOTIFY_CHANNEL_ID)
    if channel is None:
        return

    # 作業VCに入った
    if before.channel is None and after.channel is not None:
        if after.channel.id == WORK_VC_ID:
            active_workers.add(member.id)
            work_start_times[member.id] = datetime.now()

            await channel.send(
                f"🧑‍🎨 {member.mention} が作業を開始しました\n"
                f"頑張ってね！"
                f"\n━━━━━━━━━━━━━━━━━━━━"
            )

    # 作業VCから抜けた
    if before.channel is not None and after.channel is None:
        if before.channel.id == WORK_VC_ID:
            active_workers.discard(member.id)

            start_time = work_start_times.pop(member.id, None)

            if start_time is None:
                work_time_text = "不明"
            else:
                elapsed = datetime.now() - start_time
                work_time_text = format_time(
                    elapsed.total_seconds()
                )

            results = user_results.pop(member.id, {})

            work_results = results.get("work", {})
            distraction_results = results.get("distractions", {})

            result_lines = [
                f"📊 {member.mention} の今回の作業結果",
                "",
                f"⏱️ 総作業時間：{work_time_text}",
                "",
            ]

            if work_results:
                result_lines.append("🎨 作業")
                for app_name, seconds in work_results.items():
                    if seconds > 0:
                        result_lines.append(
                            f"🗿 {app_name}：{format_time(seconds)}"
                        )
                result_lines.append("")

            if distraction_results:
                result_lines.append("🚨 誘惑")
                for app_name, seconds in distraction_results.items():
                    if seconds > 0:
                        result_lines.append(
                            f"⚠️ {app_name}：{format_time(seconds)}"
                        )
                result_lines.append("")

            result_lines.append("お疲れさまでした！")
            result_lines.append("━━━━━━━━━━━━━━━━━━━━")

            await channel.send("\n".join(result_lines))


client.run(TOKEN)