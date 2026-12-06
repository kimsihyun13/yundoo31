from __future__ import annotations

import logging
import os
import sqlite3
import unicodedata
import json
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

import discord
from discord import app_commands
from discord.ext import commands
from dotenv import load_dotenv
from dashboard import start_dashboard

# ------------------------------------------------------------
# Configuration
# ------------------------------------------------------------

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")
DB_PATH = Path(os.getenv("YEONDU_DB_PATH", str(BASE_DIR / "yeondu.db")))
DB_PATH.parent.mkdir(parents=True, exist_ok=True)
TOKEN = os.getenv("DISCORD_TOKEN")

if not TOKEN:
    raise RuntimeError(
        "DISCORD_TOKEN is missing. Add it to the .env file or hosting environment variables."
    )

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
log = logging.getLogger("yeondu")

# SQLite is intentionally used to keep the bot free of external database costs.
db = sqlite3.connect(DB_PATH)
db.row_factory = sqlite3.Row
db.execute("PRAGMA journal_mode=WAL")
db.execute("PRAGMA foreign_keys=ON")


def init_db() -> None:
    db.executescript(
        """
        CREATE TABLE IF NOT EXISTS guild_settings (
            guild_id INTEGER PRIMARY KEY,
            filter_enabled INTEGER NOT NULL DEFAULT 1,
            welcome_channel_id INTEGER,
            log_channel_id INTEGER
        );

        CREATE TABLE IF NOT EXISTS filter_terms (
            guild_id INTEGER NOT NULL,
            term TEXT NOT NULL,
            normalized_term TEXT NOT NULL,
            created_by INTEGER NOT NULL,
            created_at TEXT NOT NULL,
            PRIMARY KEY (guild_id, normalized_term)
        );

        CREATE TABLE IF NOT EXISTS warnings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            guild_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            moderator_id INTEGER NOT NULL,
            reason TEXT NOT NULL,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS filter_counts (
            guild_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            message_count INTEGER NOT NULL DEFAULT 0,
            match_count INTEGER NOT NULL DEFAULT 0,
            first_seen TEXT NOT NULL,
            last_seen TEXT NOT NULL,
            PRIMARY KEY (guild_id, user_id)
        );

        CREATE TABLE IF NOT EXISTS filter_term_counts (
            guild_id INTEGER NOT NULL,
            normalized_term TEXT NOT NULL,
            term TEXT NOT NULL,
            hit_count INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (guild_id, normalized_term)
        );

        CREATE TABLE IF NOT EXISTS filter_user_term_counts (
            guild_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            normalized_term TEXT NOT NULL,
            term TEXT NOT NULL,
            hit_count INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (guild_id, user_id, normalized_term)
        );

        CREATE TABLE IF NOT EXISTS filter_daily_counts (
            guild_id INTEGER NOT NULL,
            day TEXT NOT NULL,
            message_count INTEGER NOT NULL DEFAULT 0,
            match_count INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (guild_id, day)
        );

        CREATE TABLE IF NOT EXISTS filter_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            guild_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            channel_id INTEGER NOT NULL,
            match_count INTEGER NOT NULL,
            matched_terms TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        """
    )
    db.commit()


def ensure_guild(guild_id: int) -> sqlite3.Row:
    db.execute(
        "INSERT OR IGNORE INTO guild_settings (guild_id) VALUES (?)",
        (guild_id,),
    )
    db.commit()
    row = db.execute(
        "SELECT * FROM guild_settings WHERE guild_id = ?", (guild_id,)
    ).fetchone()
    assert row is not None
    return row


def normalize_term(value: str) -> str:
    """Normalize Unicode and case, while retaining spaces and punctuation."""
    return unicodedata.normalize("NFKC", value).casefold().strip()


def format_dt(value: Optional[datetime]) -> str:
    if value is None:
        return "알 수 없음"
    return discord.utils.format_dt(value, style="F")


def is_staff(member: discord.Member) -> bool:
    return member.guild_permissions.manage_messages or member.guild_permissions.administrator


def can_moderate_target(
    interaction: discord.Interaction, target: discord.Member, *, require_bot_hierarchy: bool = True
) -> Optional[str]:
    actor = interaction.user
    guild = interaction.guild
    if not isinstance(actor, discord.Member) or guild is None:
        return "서버에서만 사용할 수 있는 명령어야."
    if target.id == guild.owner_id:
        return "서버 소유자에게는 이 작업을 할 수 없어."
    if target.id == actor.id:
        return "자기 자신에게는 이 작업을 할 수 없어."
    if target.top_role >= actor.top_role and actor.id != guild.owner_id:
        return "자신과 같거나 높은 역할의 멤버에게는 실행할 수 없어."
    bot_member = guild.me
    if require_bot_hierarchy and bot_member is not None and target.top_role >= bot_member.top_role:
        return "연두의 역할이 대상보다 낮거나 같아. 서버 설정에서 연두 역할을 대상 역할보다 위로 올려 줘."
    return None


init_db()

# ------------------------------------------------------------
# Bot setup
# ------------------------------------------------------------

intents = discord.Intents.default()
intents.members = True
intents.message_content = True

bot = commands.Bot(command_prefix="!", intents=intents)
_commands_synced = False


_dashboard_runner = None


@bot.event
async def on_ready() -> None:
    global _commands_synced, _dashboard_runner
    if not _commands_synced:
        try:
            synced = await bot.tree.sync()
            log.info("Synced %s application commands", len(synced))
            _commands_synced = True
        except discord.HTTPException:
            log.exception("Could not sync application commands")

    if bot.user:
        await bot.change_presence(
            activity=discord.Game(name="/help | 연두와 함께 서버 관리 🌱")
        )
        log.info("Logged in as %s (ID: %s)", bot.user, bot.user.id)

    if _dashboard_runner is None and os.getenv("DASHBOARD_PASSWORD"):
        try:
            _dashboard_runner = await start_dashboard(bot, db)
        except Exception:
            log.exception("Could not start Yeondu dashboard")
    elif not os.getenv("DASHBOARD_PASSWORD"):
        log.warning("Dashboard is disabled: set DASHBOARD_PASSWORD to enable it")


@bot.event
async def on_member_join(member: discord.Member) -> None:
    settings = ensure_guild(member.guild.id)
    channel_id = settings["welcome_channel_id"]
    if not channel_id:
        return

    channel = member.guild.get_channel(channel_id)
    if not isinstance(channel, discord.TextChannel):
        return

    embed = discord.Embed(
        title="🌱 새로운 멤버가 왔어!",
        description=(
            f"**{discord.utils.escape_markdown(member.display_name)}**님, 환영해!\n"
            f"우리 서버의 **{member.guild.member_count}번째 멤버**야."
        ),
        color=discord.Color.green(),
        timestamp=discord.utils.utcnow(),
    )
    embed.set_thumbnail(url=member.display_avatar.url)
    embed.set_footer(text=member.guild.name)
    try:
        await channel.send(embed=embed)
    except discord.Forbidden:
        log.warning("No permission to send welcome message in guild %s", member.guild.id)


@bot.event
async def on_message(message: discord.Message) -> None:
    """Count registered words without deleting or editing the user's message."""
    if message.guild is None or message.author.bot or not message.content:
        return

    settings = ensure_guild(message.guild.id)
    if not settings["filter_enabled"]:
        return

    normalized_content = normalize_term(message.content)
    terms = db.execute(
        "SELECT term, normalized_term FROM filter_terms WHERE guild_id = ?",
        (message.guild.id,),
    ).fetchall()

    matched = []
    for row in terms:
        term = row["normalized_term"]
        occurrences = normalized_content.count(term) if term else 0
        if occurrences:
            matched.append({"term": row["term"], "normalized_term": term, "hits": occurrences})

    if not matched:
        return

    now = discord.utils.utcnow()
    now_text = now.isoformat()
    day = now.date().isoformat()
    message_hits = sum(item["hits"] for item in matched)
    matched_names = [item["term"] for item in matched]
    guild_id = message.guild.id
    user_id = message.author.id
    channel_id = message.channel.id

    db.execute(
        "INSERT INTO filter_counts (guild_id, user_id, message_count, match_count, first_seen, last_seen) "
        "VALUES (?, ?, 1, ?, ?, ?) "
        "ON CONFLICT(guild_id, user_id) DO UPDATE SET "
        "message_count = message_count + 1, match_count = match_count + excluded.match_count, last_seen = excluded.last_seen",
        (guild_id, user_id, message_hits, now_text, now_text),
    )

    for item in matched:
        db.execute(
            "INSERT INTO filter_term_counts (guild_id, normalized_term, term, hit_count) "
            "VALUES (?, ?, ?, ?) ON CONFLICT(guild_id, normalized_term) DO UPDATE SET "
            "term = excluded.term, hit_count = hit_count + excluded.hit_count",
            (guild_id, item["normalized_term"], item["term"], item["hits"]),
        )
        db.execute(
            "INSERT INTO filter_user_term_counts (guild_id, user_id, normalized_term, term, hit_count) "
            "VALUES (?, ?, ?, ?, ?) ON CONFLICT(guild_id,user_id,normalized_term) DO UPDATE SET "
            "term = excluded.term, hit_count = hit_count + excluded.hit_count",
            (guild_id, user_id, item["normalized_term"], item["term"], item["hits"]),
        )

    db.execute(
        "INSERT INTO filter_daily_counts (guild_id, day, message_count, match_count) "
        "VALUES (?, ?, 1, ?) ON CONFLICT(guild_id,day) DO UPDATE SET "
        "message_count = message_count + 1, match_count = match_count + excluded.match_count",
        (guild_id, day, message_hits),
    )
    db.execute(
        "INSERT INTO filter_events (guild_id, user_id, channel_id, match_count, matched_terms, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (guild_id, user_id, channel_id, message_hits, json.dumps(matched_names, ensure_ascii=False), now_text),
    )
    # Keep recent event rows bounded. Aggregate totals remain in the count tables.
    db.execute(
        "DELETE FROM filter_events WHERE guild_id = ? AND id NOT IN "
        "(SELECT id FROM filter_events WHERE guild_id = ? ORDER BY id DESC LIMIT 500)",
        (guild_id, guild_id),
    )
    db.commit()

    log_channel_id = settings["log_channel_id"]
    if log_channel_id:
        log_channel = message.guild.get_channel(log_channel_id)
        if isinstance(log_channel, discord.TextChannel):
            embed = discord.Embed(
                title="🌱 금지 단어 감지 기록",
                color=discord.Color.orange(),
                timestamp=now,
            )
            embed.add_field(name="사용자", value=f"{message.author} ({user_id})", inline=False)
            embed.add_field(name="채널", value=message.channel.mention, inline=True)
            embed.add_field(name="감지 메시지", value="1개", inline=True)
            embed.add_field(name="단어 일치", value=f"{message_hits}회", inline=True)
            embed.add_field(name="감지 단어", value=" · ".join(matched_names)[:1000], inline=False)
            try:
                await log_channel.send(embed=embed)
            except (discord.Forbidden, discord.HTTPException):
                log.warning("Could not post filter log in guild %s", guild_id)


# ------------------------------------------------------------
# Error handling helpers
# ------------------------------------------------------------

async def reply_error(interaction: discord.Interaction, text: str) -> None:
    if interaction.response.is_done():
        await interaction.followup.send(f"❌ {text}", ephemeral=True)
    else:
        await interaction.response.send_message(f"❌ {text}", ephemeral=True)


@bot.tree.error
async def on_app_command_error(
    interaction: discord.Interaction, error: app_commands.AppCommandError
) -> None:
    original = getattr(error, "original", error)
    if isinstance(original, app_commands.MissingPermissions):
        message = "이 명령어를 사용할 권한이 없어."
    elif isinstance(original, app_commands.CommandOnCooldown):
        message = "잠깐 쉬었다가 다시 사용해 줘."
    elif isinstance(original, discord.Forbidden):
        message = "연두에게 필요한 디스코드 권한이 없어. 역할 및 채널 권한을 확인해 줘."
    elif isinstance(original, discord.NotFound):
        message = "대상을 찾을 수 없어. 이미 삭제되었거나 서버에 없을 수 있어."
    else:
        log.exception("Application command failed", exc_info=original)
        message = "명령어 실행 중 오류가 발생했어. 잠시 후 다시 시도해 줘."
    try:
        await reply_error(interaction, message)
    except discord.HTTPException:
        log.exception("Could not send command error response")


# ------------------------------------------------------------
# Basic and information commands
# ------------------------------------------------------------

@bot.tree.command(name="ping", description="연두의 응답 속도를 확인해.")
async def ping(interaction: discord.Interaction) -> None:
    ms = round(bot.latency * 1000)
    await interaction.response.send_message(f"🏓 퐁! 연두의 응답 속도는 **{ms}ms**야.")


@bot.tree.command(name="help", description="연두의 명령어를 확인해.")
async def help_command(interaction: discord.Interaction) -> None:
    embed = discord.Embed(
        title="🌱 연두 사용 설명서",
        description="아래 슬래시 명령어를 채팅창에 입력해 봐.",
        color=discord.Color.green(),
    )
    embed.add_field(
        name="기본·정보",
        value="`/ping` · `/userinfo` · `/serverinfo` · `/avatar`",
        inline=False,
    )
    embed.add_field(
        name="욕설 필터 (메시지 관리 권한)",
        value=(
            "`/filter_add` 단어 추가 · `/filter_remove` 단어 삭제\n"
            "`/filter_list` 목록 확인 · `/filter_toggle` 감지 켜기/끄기\n"
            "`/filter_count` 사용자 누적 기록 · `/filter_stats` 서버 통계\n"
            "`/filter_log` 감지 로그 채널 설정"
        ),
        inline=False,
    )
    embed.add_field(
        name="관리",
        value=(
            "`/warn` 경고 · `/warnings` 경고 확인 · `/warnings_reset` 초기화\n"
            "`/kick` 추방 · `/ban` 차단 · `/timeout` 시간 제한 · `/clear` 메시지 삭제"
        ),
        inline=False,
    )
    embed.add_field(
        name="편의·설정",
        value="`/poll` 투표 · `/announce` 공지 · `/welcome_channel` 환영 채널 설정",
        inline=False,
    )
    embed.set_footer(text="서버별 필터와 설정은 각각 따로 저장돼.")
    await interaction.response.send_message(embed=embed, ephemeral=True)


@bot.tree.command(name="userinfo", description="멤버 정보를 확인해.")
@app_commands.guild_only()
@app_commands.describe(member="정보를 확인할 멤버 (생략하면 나)")
async def userinfo(
    interaction: discord.Interaction, member: Optional[discord.Member] = None
) -> None:
    target = member or interaction.user
    if not isinstance(target, discord.Member):
        return await reply_error(interaction, "서버에서만 사용할 수 있어.")

    embed = discord.Embed(
        title=f"👤 {discord.utils.escape_markdown(target.display_name)}",
        color=discord.Color.blurple(),
    )
    embed.set_thumbnail(url=target.display_avatar.url)
    embed.add_field(name="사용자 ID", value=str(target.id), inline=False)
    embed.add_field(name="계정 생성", value=format_dt(target.created_at), inline=False)
    embed.add_field(name="서버 가입", value=format_dt(target.joined_at), inline=False)
    embed.add_field(name="최고 역할", value=target.top_role.mention, inline=False)
    await interaction.response.send_message(embed=embed)


@bot.tree.command(name="serverinfo", description="현재 서버 정보를 확인해.")
@app_commands.guild_only()
async def serverinfo(interaction: discord.Interaction) -> None:
    guild = interaction.guild
    if guild is None:
        return await reply_error(interaction, "서버에서만 사용할 수 있어.")

    embed = discord.Embed(title=f"🏠 {guild.name}", color=discord.Color.blurple())
    if guild.icon:
        embed.set_thumbnail(url=guild.icon.url)
    embed.add_field(name="서버 ID", value=str(guild.id), inline=False)
    embed.add_field(name="멤버", value=str(guild.member_count or "알 수 없음"), inline=True)
    embed.add_field(name="역할", value=str(len(guild.roles)), inline=True)
    embed.add_field(name="채널", value=str(len(guild.channels)), inline=True)
    embed.add_field(name="생성일", value=format_dt(guild.created_at), inline=False)
    await interaction.response.send_message(embed=embed)


@bot.tree.command(name="avatar", description="멤버의 프로필 사진을 보여 줘.")
@app_commands.guild_only()
@app_commands.describe(member="사진을 확인할 멤버 (생략하면 나)")
async def avatar(
    interaction: discord.Interaction, member: Optional[discord.Member] = None
) -> None:
    target = member or interaction.user
    embed = discord.Embed(
        title=f"{discord.utils.escape_markdown(target.display_name)}의 프로필 사진",
        color=discord.Color.green(),
    )
    embed.set_image(url=target.display_avatar.url)
    await interaction.response.send_message(embed=embed)


# ------------------------------------------------------------
# Custom profanity / phrase filter
# ------------------------------------------------------------

@bot.tree.command(name="filter_add", description="서버의 금지 단어나 문구를 추가해.")
@app_commands.guild_only()
@app_commands.default_permissions(manage_messages=True)
@app_commands.describe(term="감지할 단어나 문구 (최대 80자)")
async def filter_add(interaction: discord.Interaction, term: str) -> None:
    if not isinstance(interaction.user, discord.Member) or not is_staff(interaction.user):
        return await reply_error(interaction, "메시지 관리 권한이 필요해.")
    guild = interaction.guild
    if guild is None:
        return await reply_error(interaction, "서버에서만 사용할 수 있어.")

    if len(term.strip()) > 80:
        return await reply_error(interaction, "단어나 문구는 80자 이하로 입력해 줘.")
    normalized = normalize_term(term)
    if not normalized:
        return await reply_error(interaction, "빈 단어는 등록할 수 없어.")
    try:
        db.execute(
            "INSERT INTO filter_terms (guild_id, term, normalized_term, created_by, created_at) VALUES (?, ?, ?, ?, ?)",
            (guild.id, term.strip(), normalized, interaction.user.id, discord.utils.utcnow().isoformat()),
        )
        db.commit()
    except sqlite3.IntegrityError:
        return await reply_error(interaction, "이미 등록된 단어 또는 문구야.")

    await interaction.response.send_message(
        f"✅ 이 서버의 금지 단어 목록에 **{discord.utils.escape_markdown(term.strip())}**을(를) 추가했어.",
        ephemeral=True,
    )


@bot.tree.command(name="filter_remove", description="서버의 금지 단어나 문구를 삭제해.")
@app_commands.guild_only()
@app_commands.default_permissions(manage_messages=True)
@app_commands.describe(term="목록에서 삭제할 단어나 문구")
async def filter_remove(interaction: discord.Interaction, term: str) -> None:
    if not isinstance(interaction.user, discord.Member) or not is_staff(interaction.user):
        return await reply_error(interaction, "메시지 관리 권한이 필요해.")
    guild = interaction.guild
    if guild is None:
        return await reply_error(interaction, "서버에서만 사용할 수 있어.")

    if len(term.strip()) > 80:
        return await reply_error(interaction, "단어나 문구는 80자 이하로 입력해 줘.")
    cursor = db.execute(
        "DELETE FROM filter_terms WHERE guild_id = ? AND normalized_term = ?",
        (guild.id, normalize_term(term)),
    )
    db.commit()
    if cursor.rowcount == 0:
        return await reply_error(interaction, "그 단어나 문구는 목록에 없어.")
    await interaction.response.send_message("🗑️ 금지 단어를 삭제했어.", ephemeral=True)


@bot.tree.command(name="filter_list", description="이 서버에 등록된 금지 단어 목록을 확인해.")
@app_commands.guild_only()
@app_commands.default_permissions(manage_messages=True)
@app_commands.describe(page="확인할 페이지 (한 페이지에 20개)")
async def filter_list(
    interaction: discord.Interaction, page: app_commands.Range[int, 1, 100] = 1
) -> None:
    if not isinstance(interaction.user, discord.Member) or not is_staff(interaction.user):
        return await reply_error(interaction, "메시지 관리 권한이 필요해.")
    guild = interaction.guild
    if guild is None:
        return await reply_error(interaction, "서버에서만 사용할 수 있어.")

    total = db.execute(
        "SELECT COUNT(*) AS total FROM filter_terms WHERE guild_id = ?", (guild.id,)
    ).fetchone()["total"]
    rows = db.execute(
        "SELECT term FROM filter_terms WHERE guild_id = ? ORDER BY normalized_term LIMIT 20 OFFSET ?",
        (guild.id, (page - 1) * 20),
    ).fetchall()
    if not rows:
        message = "등록된 금지 단어가 없어." if total == 0 else "그 페이지에는 항목이 없어."
        return await interaction.response.send_message(message, ephemeral=True)

    lines = [f"`{(page - 1) * 20 + i}` · {discord.utils.escape_markdown(row['term'])}" for i, row in enumerate(rows, 1)]
    embed = discord.Embed(
        title="📋 연두 금지 단어 목록",
        description="\n".join(lines),
        color=discord.Color.orange(),
    )
    embed.set_footer(text=f"총 {total}개 · {page}페이지")
    await interaction.response.send_message(embed=embed, ephemeral=True)


@bot.tree.command(name="filter_toggle", description="이 서버의 욕설·금지어 감지를 켜거나 꺼.")
@app_commands.guild_only()
@app_commands.default_permissions(manage_messages=True)
@app_commands.describe(enabled="True면 감지 켜기, False면 감지 끄기")
async def filter_toggle(interaction: discord.Interaction, enabled: bool) -> None:
    if not isinstance(interaction.user, discord.Member) or not is_staff(interaction.user):
        return await reply_error(interaction, "메시지 관리 권한이 필요해.")
    guild = interaction.guild
    if guild is None:
        return await reply_error(interaction, "서버에서만 사용할 수 있어.")
    ensure_guild(guild.id)
    db.execute(
        "UPDATE guild_settings SET filter_enabled = ? WHERE guild_id = ?",
        (1 if enabled else 0, guild.id),
    )
    db.commit()
    state = "켜졌어" if enabled else "꺼졌어"
    await interaction.response.send_message(f"🌱 이 서버의 단어 감지가 {state}.", ephemeral=True)


@bot.tree.command(name="filter_log", description="금지 단어 감지 기록을 보낼 채널을 설정해.")
@app_commands.guild_only()
@app_commands.default_permissions(manage_guild=True)
@app_commands.describe(channel="감지 기록을 보낼 채널")
async def filter_log(interaction: discord.Interaction, channel: Optional[discord.TextChannel]) -> None:
    if not isinstance(interaction.user, discord.Member) or not interaction.user.guild_permissions.manage_guild:
        return await reply_error(interaction, "서버 관리 권한이 필요해.")
    guild = interaction.guild
    if guild is None:
        return await reply_error(interaction, "서버에서만 사용할 수 있어.")
    ensure_guild(guild.id)
    db.execute(
        "UPDATE guild_settings SET log_channel_id = ? WHERE guild_id = ?",
        (channel.id if channel else None, guild.id),
    )
    db.commit()
    text = f"{channel.mention}으로 설정했어." if channel else "감지 기록 채널을 해제했어."
    await interaction.response.send_message(f"✅ {text}", ephemeral=True)


@bot.tree.command(name="filter_count", description="내 감지 기록 또는 특정 멤버의 기록을 확인해.")
@app_commands.guild_only()
@app_commands.describe(member="관리자가 조회할 멤버 (생략하면 나)")
async def filter_count(
    interaction: discord.Interaction, member: Optional[discord.Member] = None
) -> None:
    guild = interaction.guild
    if guild is None or not isinstance(interaction.user, discord.Member):
        return await reply_error(interaction, "서버에서만 사용할 수 있어.")
    target = member or interaction.user
    if target.id != interaction.user.id and not is_staff(interaction.user):
        return await reply_error(interaction, "다른 멤버의 기록을 보려면 메시지 관리 권한이 필요해.")

    row = db.execute(
        "SELECT message_count, match_count, first_seen, last_seen FROM filter_counts "
        "WHERE guild_id = ? AND user_id = ?",
        (guild.id, target.id),
    ).fetchone()
    terms = db.execute(
        "SELECT term, hit_count FROM filter_user_term_counts WHERE guild_id = ? AND user_id = ? "
        "ORDER BY hit_count DESC LIMIT 10",
        (guild.id, target.id),
    ).fetchall()
    messages = row["message_count"] if row else 0
    matches = row["match_count"] if row else 0
    embed = discord.Embed(
        title=f"📊 {discord.utils.escape_markdown(target.display_name)}의 감지 기록",
        color=discord.Color.green(),
    )
    embed.add_field(name="감지 메시지", value=f"**{messages:,}회**", inline=True)
    embed.add_field(name="단어 일치 횟수", value=f"**{matches:,}회**", inline=True)
    if terms:
        embed.add_field(
            name="단어별 기록",
            value="\n".join(f"• {discord.utils.escape_markdown(item['term'])}: {item['hit_count']:,}회" for item in terms),
            inline=False,
        )
    else:
        embed.add_field(name="단어별 기록", value="아직 기록이 없어.", inline=False)
    embed.set_footer(text="메시지는 삭제하지 않고 감지 횟수만 기록해.")
    await interaction.response.send_message(embed=embed, ephemeral=True)


@bot.tree.command(name="filter_stats", description="이 서버의 금지어 감지 통계를 확인해.")
@app_commands.guild_only()
@app_commands.default_permissions(manage_messages=True)
async def filter_stats(interaction: discord.Interaction) -> None:
    guild = interaction.guild
    if guild is None or not isinstance(interaction.user, discord.Member) or not is_staff(interaction.user):
        return await reply_error(interaction, "서버 전체 통계를 보려면 메시지 관리 권한이 필요해.")
    totals = db.execute(
        "SELECT COALESCE(SUM(message_count),0) AS messages, COALESCE(SUM(match_count),0) AS matches, COUNT(*) AS users "
        "FROM filter_counts WHERE guild_id = ?",
        (guild.id,),
    ).fetchone()
    top_users = db.execute(
        "SELECT user_id, match_count FROM filter_counts WHERE guild_id = ? "
        "ORDER BY match_count DESC LIMIT 5",
        (guild.id,),
    ).fetchall()
    top_terms = db.execute(
        "SELECT term, hit_count FROM filter_term_counts WHERE guild_id = ? "
        "ORDER BY hit_count DESC LIMIT 5",
        (guild.id,),
    ).fetchall()
    embed = discord.Embed(title="🌱 서버 금지어 감지 통계", color=discord.Color.green())
    embed.add_field(name="감지 메시지", value=f"{totals['messages']:,}회", inline=True)
    embed.add_field(name="단어 일치", value=f"{totals['matches']:,}회", inline=True)
    embed.add_field(name="감지 사용자", value=f"{totals['users']:,}명", inline=True)
    user_lines = []
    for index, row in enumerate(top_users, 1):
        user_lines.append(f"{index}. <@{row['user_id']}> · {row['match_count']:,}회")
    term_lines = [f"• {discord.utils.escape_markdown(row['term'])} · {row['hit_count']:,}회" for row in top_terms]
    embed.add_field(name="감지 횟수 상위 사용자", value="\n".join(user_lines) or "기록 없음", inline=False)
    embed.add_field(name="자주 감지된 단어", value="\n".join(term_lines) or "기록 없음", inline=False)
    await interaction.response.send_message(embed=embed, ephemeral=True)


@bot.tree.command(name="welcome_channel", description="새 멤버 환영 메시지 채널을 설정해.")
@app_commands.guild_only()
@app_commands.default_permissions(manage_guild=True)
@app_commands.describe(channel="환영 메시지를 보낼 채널")
async def welcome_channel(
    interaction: discord.Interaction, channel: Optional[discord.TextChannel]
) -> None:
    if not isinstance(interaction.user, discord.Member) or not interaction.user.guild_permissions.manage_guild:
        return await reply_error(interaction, "서버 관리 권한이 필요해.")
    guild = interaction.guild
    if guild is None:
        return await reply_error(interaction, "서버에서만 사용할 수 있어.")
    ensure_guild(guild.id)
    db.execute(
        "UPDATE guild_settings SET welcome_channel_id = ? WHERE guild_id = ?",
        (channel.id if channel else None, guild.id),
    )
    db.commit()
    text = f"{channel.mention}으로 설정했어." if channel else "환영 메시지를 해제했어."
    await interaction.response.send_message(f"✅ {text}", ephemeral=True)


# ------------------------------------------------------------
# Warnings
# ------------------------------------------------------------

@bot.tree.command(name="warn", description="멤버에게 경고를 추가해.")
@app_commands.guild_only()
@app_commands.default_permissions(moderate_members=True)
@app_commands.describe(member="경고할 멤버", reason="경고 사유")
async def warn(
    interaction: discord.Interaction,
    member: discord.Member,
    reason: str = "규칙 위반",
) -> None:
    if not isinstance(interaction.user, discord.Member) or not interaction.user.guild_permissions.moderate_members:
        return await reply_error(interaction, "멤버 관리 권한이 필요해.")
    if not reason.strip() or len(reason) > 300:
        return await reply_error(interaction, "경고 사유는 1~300자로 입력해 줘.")
    problem = can_moderate_target(interaction, member, require_bot_hierarchy=False)
    if problem:
        return await reply_error(interaction, problem)
    guild = interaction.guild
    assert guild is not None
    db.execute(
        "INSERT INTO warnings (guild_id, user_id, moderator_id, reason, created_at) VALUES (?, ?, ?, ?, ?)",
        (guild.id, member.id, interaction.user.id, reason, discord.utils.utcnow().isoformat()),
    )
    db.commit()
    count = db.execute(
        "SELECT COUNT(*) AS total FROM warnings WHERE guild_id = ? AND user_id = ?",
        (guild.id, member.id),
    ).fetchone()["total"]
    await interaction.response.send_message(
        f"⚠️ {member.mention}에게 경고를 추가했어. 현재 경고 **{count}회**야.\n사유: {discord.utils.escape_markdown(reason)}"
    )


@bot.tree.command(name="warnings", description="멤버의 경고 횟수와 최근 기록을 확인해.")
@app_commands.guild_only()
@app_commands.default_permissions(moderate_members=True)
@app_commands.describe(member="확인할 멤버")
async def warnings(interaction: discord.Interaction, member: discord.Member) -> None:
    if not isinstance(interaction.user, discord.Member) or not interaction.user.guild_permissions.moderate_members:
        return await reply_error(interaction, "멤버 관리 권한이 필요해.")
    guild = interaction.guild
    assert guild is not None
    rows = db.execute(
        "SELECT moderator_id, reason, created_at FROM warnings WHERE guild_id = ? AND user_id = ? ORDER BY id DESC LIMIT 10",
        (guild.id, member.id),
    ).fetchall()
    total = db.execute(
        "SELECT COUNT(*) AS total FROM warnings WHERE guild_id = ? AND user_id = ?",
        (guild.id, member.id),
    ).fetchone()["total"]
    embed = discord.Embed(
        title=f"⚠️ {discord.utils.escape_markdown(member.display_name)}의 경고 기록",
        description=f"누적 경고: **{total}회**",
        color=discord.Color.orange(),
    )
    if rows:
        detail = []
        for row in rows:
            detail.append(
                f"• {discord.utils.escape_markdown(row['reason'])} · <@{row['moderator_id']}> · {row['created_at'][:10]}"
            )
        embed.add_field(name="최근 기록 (최대 10개)", value="\n".join(detail)[:1024], inline=False)
    else:
        embed.add_field(name="기록", value="경고 기록이 없어.", inline=False)
    await interaction.response.send_message(embed=embed, ephemeral=True)


@bot.tree.command(name="warnings_reset", description="멤버의 경고 기록을 모두 초기화해.")
@app_commands.guild_only()
@app_commands.default_permissions(moderate_members=True)
@app_commands.describe(member="초기화할 멤버")
async def warnings_reset(interaction: discord.Interaction, member: discord.Member) -> None:
    if not isinstance(interaction.user, discord.Member) or not interaction.user.guild_permissions.moderate_members:
        return await reply_error(interaction, "멤버 관리 권한이 필요해.")
    if member.id == (interaction.guild.owner_id if interaction.guild else None):
        return await reply_error(interaction, "서버 소유자의 기록은 초기화할 수 없어.")
    guild = interaction.guild
    assert guild is not None
    db.execute("DELETE FROM warnings WHERE guild_id = ? AND user_id = ?", (guild.id, member.id))
    db.commit()
    await interaction.response.send_message(f"✅ {member.mention}의 경고 기록을 초기화했어.")


# ------------------------------------------------------------
# Moderation commands
# ------------------------------------------------------------

@bot.tree.command(name="kick", description="멤버를 서버에서 내보내.")
@app_commands.guild_only()
@app_commands.default_permissions(kick_members=True)
@app_commands.describe(member="내보낼 멤버", reason="사유")
async def kick(
    interaction: discord.Interaction,
    member: discord.Member,
    reason: str = "사유 없음",
) -> None:
    if not isinstance(interaction.user, discord.Member) or not interaction.user.guild_permissions.kick_members:
        return await reply_error(interaction, "멤버 추방 권한이 필요해.")
    if not reason.strip() or len(reason) > 300:
        return await reply_error(interaction, "사유는 1~300자로 입력해 줘.")
    problem = can_moderate_target(interaction, member)
    if problem:
        return await reply_error(interaction, problem)
    await member.kick(reason=f"{reason} | By {interaction.user} ({interaction.user.id})")
    await interaction.response.send_message(f"👢 {member}님을 서버에서 내보냈어. 사유: {discord.utils.escape_markdown(reason)}")


@bot.tree.command(name="ban", description="멤버를 서버에서 차단해.")
@app_commands.guild_only()
@app_commands.default_permissions(ban_members=True)
@app_commands.describe(member="차단할 멤버", reason="사유")
async def ban(
    interaction: discord.Interaction,
    member: discord.Member,
    reason: str = "사유 없음",
) -> None:
    if not isinstance(interaction.user, discord.Member) or not interaction.user.guild_permissions.ban_members:
        return await reply_error(interaction, "멤버 차단 권한이 필요해.")
    if not reason.strip() or len(reason) > 300:
        return await reply_error(interaction, "사유는 1~300자로 입력해 줘.")
    problem = can_moderate_target(interaction, member)
    if problem:
        return await reply_error(interaction, problem)
    await member.ban(reason=f"{reason} | By {interaction.user} ({interaction.user.id})")
    await interaction.response.send_message(f"🔨 {member}님을 서버에서 차단했어. 사유: {discord.utils.escape_markdown(reason)}")


@bot.tree.command(name="timeout", description="멤버에게 시간 제한을 적용해.")
@app_commands.guild_only()
@app_commands.default_permissions(moderate_members=True)
@app_commands.describe(member="시간 제한할 멤버", minutes="시간 (1~40320분)", reason="사유")
async def timeout(
    interaction: discord.Interaction,
    member: discord.Member,
    minutes: app_commands.Range[int, 1, 40320],
    reason: str = "사유 없음",
) -> None:
    if not isinstance(interaction.user, discord.Member) or not interaction.user.guild_permissions.moderate_members:
        return await reply_error(interaction, "멤버 관리 권한이 필요해.")
    if not reason.strip() or len(reason) > 300:
        return await reply_error(interaction, "사유는 1~300자로 입력해 줘.")
    problem = can_moderate_target(interaction, member)
    if problem:
        return await reply_error(interaction, problem)
    await member.timeout(
        timedelta(minutes=minutes),
        reason=f"{reason} | By {interaction.user} ({interaction.user.id})",
    )
    await interaction.response.send_message(f"⏰ {member.mention}에게 {minutes}분 시간 제한을 적용했어.")


@bot.tree.command(name="clear", description="현재 채널의 메시지를 최대 100개 삭제해.")
@app_commands.guild_only()
@app_commands.default_permissions(manage_messages=True)
@app_commands.describe(amount="삭제할 메시지 수 (1~100)")
async def clear(interaction: discord.Interaction, amount: app_commands.Range[int, 1, 100]) -> None:
    if not isinstance(interaction.user, discord.Member) or not interaction.user.guild_permissions.manage_messages:
        return await reply_error(interaction, "메시지 관리 권한이 필요해.")
    channel = interaction.channel
    if not isinstance(channel, (discord.TextChannel, discord.Thread)):
        return await reply_error(interaction, "이 채널에서는 메시지를 삭제할 수 없어.")
    await interaction.response.defer(ephemeral=True)
    deleted = await channel.purge(limit=amount)
    await interaction.followup.send(f"🧹 메시지 **{len(deleted)}개**를 삭제했어.", ephemeral=True)


# ------------------------------------------------------------
# Utility commands
# ------------------------------------------------------------

@bot.tree.command(name="poll", description="👍/👎 투표를 만들어.")
@app_commands.guild_only()
@app_commands.describe(question="투표 질문")
async def poll(interaction: discord.Interaction, question: str) -> None:
    if not question.strip() or len(question) > 250:
        return await reply_error(interaction, "투표 질문은 1~250자로 입력해 줘.")
    embed = discord.Embed(
        title="📊 투표",
        description=question,
        color=discord.Color.green(),
        timestamp=discord.utils.utcnow(),
    )
    embed.set_footer(text=f"작성자: {interaction.user.display_name}")
    await interaction.response.send_message(embed=embed)
    message = await interaction.original_response()
    try:
        await message.add_reaction("👍")
        await message.add_reaction("👎")
    except discord.Forbidden:
        await interaction.followup.send("투표는 만들었지만 연두에게 반응 추가 권한이 없어.", ephemeral=True)


@bot.tree.command(name="announce", description="현재 채널 또는 지정한 채널에 공지를 보내.")
@app_commands.guild_only()
@app_commands.default_permissions(manage_guild=True)
@app_commands.describe(title="공지 제목", content="공지 내용", channel="보낼 채널 (생략하면 현재 채널)")
async def announce(
    interaction: discord.Interaction,
    title: str,
    content: str,
    channel: Optional[discord.TextChannel] = None,
) -> None:
    if not isinstance(interaction.user, discord.Member) or not interaction.user.guild_permissions.manage_guild:
        return await reply_error(interaction, "서버 관리 권한이 필요해.")
    if not title.strip() or len(title) > 200 or not content.strip() or len(content) > 3500:
        return await reply_error(interaction, "제목은 1~200자, 내용은 1~3500자로 입력해 줘.")
    target = channel or interaction.channel
    if not isinstance(target, discord.TextChannel):
        return await reply_error(interaction, "공지 채널을 확인해 줘.")
    embed = discord.Embed(
        title=f"📢 {title}",
        description=content,
        color=discord.Color.green(),
        timestamp=discord.utils.utcnow(),
    )
    embed.set_footer(text=f"작성자: {interaction.user.display_name}")
    await target.send(embed=embed)
    await interaction.response.send_message(f"✅ {target.mention}에 공지를 보냈어.", ephemeral=True)


# ------------------------------------------------------------
# Start
# ------------------------------------------------------------

if __name__ == "__main__":
    try:
        bot.run(TOKEN, log_handler=None)
    finally:
        db.close()
