import discord
from discord.ext import commands
import yt_dlp
import asyncio
from dotenv import load_dotenv
import os

load_dotenv()

intents = discord.Intents.default()
intents.message_content = True
bot = commands.Bot(command_prefix="!", intents=intents)

YDL_OPTIONS = {
    "format": "bestaudio/best",
    "noplaylist": True,
    "quiet": True,
    "default_search": "ytsearch",
    "remote_components": ["ejs:github"],
}

queues = {}  # guild_id -> list of (url, title, headers)

def get_queue(guild_id):
    return queues.setdefault(guild_id, [])

async def extract_info(query):
    loop = asyncio.get_event_loop()
    with yt_dlp.YoutubeDL(YDL_OPTIONS) as ydl:
        info = await loop.run_in_executor(None, lambda: ydl.extract_info(query, download=False))
        if "entries" in info:  # search result
            info = info["entries"][0]
        headers = info.get("http_headers", {})
        return info["url"], info.get("title", "Unknown"), headers

@bot.command()
async def join(ctx):
    if ctx.author.voice:
        await ctx.author.voice.channel.connect()
    else:
        await ctx.send("You need to be in a voice channel.")

@bot.command()
async def leave(ctx):
    if ctx.voice_client:
        queues[ctx.guild.id] = []  # clear queue on leave
        await ctx.voice_client.disconnect()
    else:
        await ctx.send("I'm not in a voice channel.")

@bot.command()
async def play(ctx, *, query):
    if not ctx.voice_client:
        if ctx.author.voice:
            await ctx.author.voice.channel.connect()
        else:
            await ctx.send("Join a voice channel first.")
            return

    await ctx.send(f"Searching: {query}")
    try:
        stream_url, title, headers = await extract_info(query)
    except Exception as e:
        await ctx.send(f"Couldn't find that. ({e})")
        return

    q = get_queue(ctx.guild.id)
    q.append((stream_url, title, headers))

    if not ctx.voice_client.is_playing():
        await play_next(ctx)
    else:
        await ctx.send(f"Queued: **{title}**")

async def play_next(ctx):
    q = get_queue(ctx.guild.id)
    if not q:
        return
    stream_url, title, headers = q.pop(0)

    header_str = "".join(f"{k}: {v}\r\n" for k, v in headers.items())
    ffmpeg_opts = {
        "before_options": (
            f'-headers "{header_str}" '
            "-reconnect 1 -reconnect_streamed 1 -reconnect_delay_max 5"
        ),
        "options": "-vn",
    }
    source = discord.FFmpegPCMAudio(stream_url, **ffmpeg_opts, stderr=open("ffmpeg_error.log", "w"))

    def after_play(error):
        if error:
            print(f"[Playback error] {error}")
        else:
            print("[Playback] ffmpeg exited - check ffmpeg_error.log if audio stopped early")
        fut = asyncio.run_coroutine_threadsafe(play_next(ctx), bot.loop)
        try:
            fut.result()
        except Exception as e:
            print(e)

    ctx.voice_client.play(source, after=after_play)
    await ctx.send(f"Now playing: **{title}**")

@bot.command()
async def skip(ctx):
    if ctx.voice_client and ctx.voice_client.is_playing():
        ctx.voice_client.stop()  # triggers after_play -> play_next automatically
        # if queue is empty, play_next will just return and nothing more plays
    else:
        await ctx.send("Nothing is playing.")

@bot.command()
async def stop(ctx):
    if ctx.voice_client:
        queues[ctx.guild.id] = []  # clear the queue so nothing auto-plays next
        if ctx.voice_client.is_playing():
            ctx.voice_client.stop()
        await ctx.send("Stopped and cleared the queue.")
    else:
        await ctx.send("Nothing is playing.")

bot.run(os.getenv("DISCORD_TOKEN"))
