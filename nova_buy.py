import asyncio
from datetime import datetime, timezone
import io
import json
import math
import os
import re
from threading import Thread
import time

import aiohttp
import asyncpg
from cryptography.fernet import Fernet
import discord
from discord import app_commands, ui
from discord.ext import commands
from flask import Flask
import rebootpy

# ==========================================
# 1. CONFIGURAZIONE RAPIDA (VALORI INIZIALI)
# ==========================================
BOT_CONFIG = {
    "LOG_CHANNEL_ID": 0,             # Opzionale: ID canale log (modificabile anche con /setlog)
    "VBUCK_PER_COIN": 100,           # 100 V-Bucks = 1 Nova Coin (modificabile anche con /setrate)
    "EUR_PER_COIN": 0.65,            # 1 Nova Coin = €0.65 (modificabile anche con /setprice)
    "GIFT_MESSAGE": "Grazie per aver scelto Nova Shop! ({item})",
    "PANEL_COLOR_HEX": 0x8A2BE2,     # Colore Embed pannello principale
    "SHOP_CACHE_SECONDS": 300        # Durata cache shop in secondi (5 minuti)
}

EMOJIS = {
    "coin": "🪙",
    "vbuck": "💎",
    "gift": "🎁",
    "shop": "🛒",
    "link": "🔗",
    "profile": "👤",
    "lang": "🌐",
    "check": "✅",
    "cross": "❌",
    "warn": "⚠️",
    "ticket": "🎫",
    "crown": "👑",
    "sparkle": "✨",
    "lock": "🔒"
}

# ==========================================
# 2. VARIABILI D'AMBIENTE (RENDER)
# ==========================================
DISCORD_TOKEN = os.environ.get("DISCORD_TOKEN")
DATABASE_URL = os.environ.get("DATABASE_URL")
ENCRYPTION_KEY = os.environ.get("ENCRYPTION_KEY")
RAW_ADMIN_IDS = os.environ.get("ADMIN_IDS")

if not all([DISCORD_TOKEN, DATABASE_URL, ENCRYPTION_KEY, RAW_ADMIN_IDS]):
    raise RuntimeError(
        "Variabili d'ambiente mancanti! Configura su Render: "
        "DISCORD_TOKEN, DATABASE_URL, ENCRYPTION_KEY e ADMIN_IDS."
    )

ADMIN_IDS = [int(x.strip()) for x in RAW_ADMIN_IDS.split(",") if x.strip().isdigit()]
if not ADMIN_IDS:
    raise RuntimeError("ADMIN_IDS non contiene alcun ID Discord numerico valido.")

cipher_suite = Fernet(ENCRYPTION_KEY.encode())

# ==========================================
# 3. SERVER WEB FLASK PER RENDER (KEEP-ALIVE)
# ==========================================
web_app = Flask(__name__)


@web_app.route("/")
def health_check():
    return {
        "status": "online",
        "bot": str(bot.user) if bot.user else "starting",
        "fortnite_accounts": len(fn_clients)
    }, 200


def run_flask():
    port = int(os.environ.get("PORT", 10000))
    web_app.run(host="0.0.0.0", port=port, use_reloader=False)


# ==========================================
# 4. DIZIONARIO MULTILINGUA (IT / EN / ES)
# ==========================================
STRINGS = {
    "it": {
        "panel_title": f"{EMOJIS['crown']} NOVA SHOP — Negozio Automatico Fortnite",
        "panel_desc": (
            f"{EMOJIS['sparkle']} **Benvenuto nel sistema automatico di regali!**\n\n"
            f"**1.** Clicca **{EMOJIS['link']} Collega Epic** per ricevere l'amicizia dai nostri bot.\n"
            f"**2.** Clicca **{EMOJIS['shop']} Compra Nova Coin** per scegliere la quantità e aprire un ticket.\n"
            f"**3.** Clicca **{EMOJIS['gift']} Negozio Fortnite** per riscattare istantaneamente qualsiasi skin!\n\n"
            f"{EMOJIS['warn']} *Nota: Devi accettare la richiesta d'amicizia e attendere **48 ore** per ricevere regali.*"
        ),
        "panel_footer": "Nova Shop • Consegna Istantanea 24/7",
        "lang_updated": f"{EMOJIS['check']} Lingua impostata su **Italiano** 🇮🇹!",
        "profile_title": f"{EMOJIS['profile']} Profilo di {{user}}",
        "profile_bal": f"{EMOJIS['coin']} Saldo Attuale",
        "profile_epic": f"{EMOJIS['link']} Account Epic",
        "not_linked": "Non collegato",
        "modal_title": "Collega Account Epic Games",
        "modal_label": "Il tuo Username Epic Games",
        "modal_placeholder": "Es. Ninja",
        "buy_modal_title": "Acquista Nova Coin",
        "buy_qty_label": "Quanti Nova Coin vuoi acquistare?",
        "buy_qty_placeholder": "Es. 15",
        "buy_method_label": "Metodo di pagamento",
        "buy_method_placeholder": "Es. PayPal, Crypto, Carta...",
        "buy_notes_label": "Note aggiuntive (opzionale)",
        "buy_notes_placeholder": "Inserisci eventuali dettagli o richieste...",
        "invalid_qty": f"{EMOJIS['cross']} Inserisci un numero intero valido maggiore di 0.",
        "no_bots": f"{EMOJIS['cross']} Nessun account bot online al momento.",
        "user_not_found": f"{EMOJIS['cross']} Utente Epic Games non trovato.",
        "linked_ok": (
            f"{EMOJIS['check']} Account **{{epic}}** collegato con successo!\n"
            f"📩 Le richieste d'amicizia dai nostri **{{count}} account** sono state messe in coda. **Accettale tutte subito**!"
        ),
        "ticket_title": f"{EMOJIS['ticket']} Nuova Richiesta Acquisto Nova Coin",
        "ticket_desc": (
            "**Utente:** {mention} (`{uid}`)\n"
            f"**Quantità:** {EMOJIS['coin']} `{{coins}} Nova Coin`\n"
            "**Totale stimato:** `€{price:.2f}`\n"
            "**Metodo di pagamento:** `{method}`\n"
            "**Note aggiuntive:** {notes}\n\n"
            "Un amministratore ti fornirà a breve i dettagli per il pagamento."
        ),
        "ticket_created": f"{EMOJIS['check']} Ticket aperto in {{channel}}!",
        "ticket_err": f"{EMOJIS['cross']} Impossibile creare il canale ticket. Contatta un amministratore.",
        "ticket_closing": f"{EMOJIS['lock']} Generazione transcript e chiusura ticket tra 5 secondi...",
        "ticket_approved": f"{EMOJIS['check']} Pagamento approvato! Accredito di **{{coins}} Nova Coin** completato per <@{{uid}}>. Generazione transcript e chiusura tra 5 secondi...",
        "transcript_dm": f"📄 Ecco il transcript del tuo ticket **`{{channel}}`** su **Nova Shop**.",
        "shop_err": f"{EMOJIS['cross']} Impossibile recuperare gli oggetti del negozio al momento.",
        "shop_header": f"{EMOJIS['gift']} **Negozio Regali** • Pagina **{{page}}/{{total}}** *(Tasso: `{{rate}}` {EMOJIS['vbuck']} = `1` {EMOJIS['coin']})*:",
        "shop_placeholder": "Seleziona una skin o un oggetto...",
        "must_link": f"{EMOJIS['cross']} Devi prima collegare il tuo account Epic Games dal pannello!",
        "no_balance": f"{EMOJIS['cross']} Saldo insufficiente! Hai **{{bal}} Nova Coin**, ne servono **{{cost}}**.",
        "no_avail_acc": f"{EMOJIS['cross']} Nessun account disponibile (amicizia < 48h, V-Buck insufficienti o limite 5 regali/24h raggiunto).",
        "gift_sent": (
            f"{EMOJIS['gift']} **Regalo Inviato con Successo!**\n"
            f"Hai ricevuto **{{item}}** sull'account `{{epic}}`!\n"
            f"*(Spedito da `{{sender}}`)*"
        ),
        "epic_err": f"{EMOJIS['cross']} Errore Epic Games (saldo rimborsato): `{{err}}`"
    },
    "en": {
        "panel_title": f"{EMOJIS['crown']} NOVA SHOP — Automated Fortnite Gift Store",
        "panel_desc": (
            f"{EMOJIS['sparkle']} **Welcome to the automated gifting system!**\n\n"
            f"**1.** Click **{EMOJIS['link']} Link Epic** to receive friend requests from our bots.\n"
            f"**2.** Click **{EMOJIS['shop']} Buy Nova Coins** to choose your amount and open a ticket.\n"
            f"**3.** Click **{EMOJIS['gift']} Fortnite Shop** to claim any skin instantly as a gift!\n\n"
            f"{EMOJIS['warn']} *Note: You must accept our friend request and wait **48 hours** to receive gifts.*"
        ),
        "panel_footer": "Nova Shop • Instant 24/7 Delivery",
        "lang_updated": f"{EMOJIS['check']} Language set to **English** 🇬🇧!",
        "profile_title": f"{EMOJIS['profile']} {{user}}'s Profile",
        "profile_bal": f"{EMOJIS['coin']} Current Balance",
        "profile_epic": f"{EMOJIS['link']} Epic Account",
        "not_linked": "Not linked",
        "modal_title": "Link Epic Games Account",
        "modal_label": "Your Epic Games Username",
        "modal_placeholder": "e.g. Ninja",
        "buy_modal_title": "Buy Nova Coins",
        "buy_qty_label": "How many Nova Coins do you want?",
        "buy_qty_placeholder": "e.g. 15",
        "buy_method_label": "Payment Method",
        "buy_method_placeholder": "e.g. PayPal, Crypto, Card...",
        "buy_notes_label": "Additional Notes (optional)",
        "buy_notes_placeholder": "Any extra details or requests...",
        "invalid_qty": f"{EMOJIS['cross']} Please enter a valid whole number greater than 0.",
        "no_bots": f"{EMOJIS['cross']} No bot accounts are currently online.",
        "user_not_found": f"{EMOJIS['cross']} Epic Games user not found.",
        "linked_ok": (
            f"{EMOJIS['check']} Account **{{epic}}** linked successfully!\n"
            f"📩 Friend requests from our **{{count}} bot accounts** have been queued. **Accept them all right away**!"
        ),
        "ticket_title": f"{EMOJIS['ticket']} New Nova Coin Purchase Request",
        "ticket_desc": (
            "**User:** {mention} (`{uid}`)\n"
            f"**Amount:** {EMOJIS['coin']} `{{coins}} Nova Coins`\n"
            "**Estimated Total:** `€{price:.2f}`\n"
            "**Payment Method:** `{method}`\n"
            "**Additional Notes:** {notes}\n\n"
            "An administrator will provide payment details shortly."
        ),
        "ticket_created": f"{EMOJIS['check']} Ticket opened in {{channel}}!",
        "ticket_err": f"{EMOJIS['cross']} Unable to create ticket channel. Please contact an admin.",
        "ticket_closing": f"{EMOJIS['lock']} Generating transcript and closing ticket in 5 seconds...",
        "ticket_approved": f"{EMOJIS['check']} Payment approved! Credited **{{coins}} Nova Coins** to <@{{uid}}>. Generating transcript and closing in 5 seconds...",
        "transcript_dm": f"📄 Here is the transcript for your ticket **`{{channel}}`** on **Nova Shop**.",
        "shop_err": f"{EMOJIS['cross']} Unable to fetch shop items right now.",
        "shop_header": f"{EMOJIS['gift']} Current Gift Shop • Page {{page}}/{{total}} (Rate: {{rate}} {EMOJIS['vbuck']} = 1 {EMOJIS['coin']}):",
        "shop_placeholder": "Select a skin or item to claim...",
        "must_link": f"{EMOJIS['cross']} You must link your Epic Games account first!",
        "no_balance": f"{EMOJIS['cross']} Insufficient balance! You have {{bal}} Nova Coins, need {{cost}}.",
        "no_avail_acc": f"{EMOJIS['cross']} No accounts available (friendship < 48h, insufficient V-Bucks, or 5 gifts/24h limit reached).",
        "gift_sent": (
            f"{EMOJIS['gift']} Gift Sent Successfully!\n"
            f"You received {{item}} on {{epic}}!\n"
            f"(Sent from {{sender}})"
        ),
        "epic_err": f"{EMOJIS['cross']} Epic Games Error (balance refunded): {{err}}"
    },
    "es": {
        "panel_title": f"{EMOJIS['crown']} NOVA SHOP — Tienda Automática de Regalos",
        "panel_desc": (
            f"{EMOJIS['sparkle']} ¡Bienvenido al sistema automático de regalos!\n\n"
            f"1. Haz clic en {EMOJIS['link']} Vincular Epic para recibir solicitud de amistad.\n"
            f"2. Haz clic en {EMOJIS['shop']} Comprar Nova Coins para elegir la cantidad y abrir un ticket.\n"
            f"3. Haz clic en {EMOJIS['gift']} Tienda Fortnite para canjear cualquier skin al instante!\n\n"
            f"{EMOJIS['warn']} Nota: Debes aceptar la solicitud y esperar 48 horas para recibir regalos."
        ),
        "panel_footer": "Nova Shop • Entrega Instantánea 24/7",
        "lang_updated": f"{EMOJIS['check']} ¡Idioma cambiado a Español 🇪🇸!",
        "profile_title": f"{EMOJIS['profile']} Perfil de {{user}}",
        "profile_bal": f"{EMOJIS['coin']} Saldo Actual",
        "profile_epic": f"{EMOJIS['link']} Cuenta Epic",
        "not_linked": "No vinculada",
        "modal_title": "Vincular Cuenta de Epic Games",
        "modal_label": "Tu Usuario de Epic Games",
        "modal_placeholder": "Ej. Ninja",
        "buy_modal_title": "Comprar Nova Coins",
        "buy_qty_label": "¿Cuántos Nova Coins quieres comprar?",
        "buy_qty_placeholder": "Ej. 15",
        "buy_method_label": "Método de pago",
        "buy_method_placeholder": "Ej. PayPal, Crypto, Tarjeta...",
        "buy_notes_label": "Notas adicionales (opcional)",
        "buy_notes_placeholder": "Detalles o solicitudes adicionales...",
        "invalid_qty": f"{EMOJIS['cross']} Introduce un número entero válido mayor que 0.",
        "no_bots": f"{EMOJIS['cross']} No hay cuentas bot en línea en este momento.",
        "user_not_found": f"{EMOJIS['cross']} Usuario de Epic Games no encontrado.",
        "linked_ok": (
            f"{EMOJIS['check']} ¡Cuenta {{epic}} vinculada con éxito!\n"
            f"📩 Las solicitudes de nuestras {{count}} cuentas están en cola. ¡Acéptalas todas ahora!"
        ),
        "ticket_title": f"{EMOJIS['ticket']} Nueva Solicitud de Compra",
        "ticket_desc": (
            "Usuario: {mention} ({uid})\n"
            f"Cantidad: {EMOJIS['coin']} {{coins}} Nova Coins\n"
            "Total estimado: €{price:.2f}\n"
            "Método de pago: {method}\n"
            "Notas adicionales: {notes}\n\n"
            "Un administrador te enviará los datos de pago pronto."
        ),
        "ticket_created": f"{EMOJIS['check']} ¡Ticket abierto en {{channel}}!",
        "ticket_err": f"{EMOJIS['cross']} No se pudo crear el canal del ticket. Contacta a un administrador.",
        "ticket_closing": f"{EMOJIS['lock']} Generando transcripción y cerrando el ticket en 5 segundos...",
        "ticket_approved": f"{EMOJIS['check']} ¡Pago aprobado! Acreditadas {{coins}} Nova Coins a <@{{uid}}>. Generando transcripción y cerrando en 5 segundos...",
        "transcript_dm": f"📄 Aquí tienes la transcripción de tu ticket {{channel}} en Nova Shop.",
        "shop_err": f"{EMOJIS['cross']} No se pueden obtener los objetos de la tienda ahora mismo.",
        "shop_header": f"{EMOJIS['gift']} Tienda de Regalos • Página {{page}}/{{total}} (Tasa: {{rate}} {EMOJIS['vbuck']} = 1 {EMOJIS['coin']}):",
        "shop_placeholder": "Selecciona una skin u objeto...",
        "must_link": f"{EMOJIS['cross']} ¡Primero debes vincular tu cuenta de Epic Games!",
        "no_balance": f"{EMOJIS['cross']} ¡Saldo insuficiente! Tienes {{bal}} Nova Coins, necesitas {{cost}}.",
        "no_avail_acc": f"{EMOJIS['cross']} No hay cuentas disponibles (amistad < 48h, V-Bucks insuficientes o límite de 5 regalos/24h).",
        "gift_sent": (
            f"{EMOJIS['gift']} ¡Regalo Enviado con Éxito!\n"
            f"Has recibido {{item}} en {{epic}}!\n"
            f"(Enviado desde {{sender}})"
        ),
        "epic_err": f"{EMOJIS['cross']} Error de Epic Games (saldo reembolsado): {{err}}"
    }
}


def t(lang: str, key: str, **kwargs) -> str:
    lang_dict = STRINGS.get(lang, STRINGS["it"])
    text = lang_dict.get(key, STRINGS["it"].get(key, key))
    return text.format(**kwargs) if kwargs else text


# ==========================================
# 5. CIFRATURA & AUTO-SETUP DATABASE
# ==========================================
def encrypt_auth(details: dict) -> str:
    return cipher_suite.encrypt(json.dumps(details).encode()).decode()


def decrypt_auth(token_str: str) -> dict:
    return json.loads(cipher_suite.decrypt(token_str.encode()).decode())


db_pool = None
fn_clients = {}
starting_accounts = set()
shop_cache = {"timestamp": 0, "items": []}
friend_queue = asyncio.Queue()


async def init_database_schema():
    await db_pool.execute("""
        CREATE TABLE IF NOT EXISTS users (
            discord_id BIGINT PRIMARY KEY,
            epic_id TEXT,
            epic_name TEXT,
            balance INTEGER DEFAULT 0,
            lang TEXT DEFAULT 'it'
        );
        CREATE TABLE IF NOT EXISTS settings (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS bot_accounts (
            epic_id TEXT PRIMARY KEY,
            display_name TEXT NOT NULL,
            device_auth_enc TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS friendships (
            bot_epic_id TEXT NOT NULL,
            user_epic_id TEXT NOT NULL,
            added_at TIMESTAMPTZ DEFAULT NOW(),
            PRIMARY KEY (bot_epic_id, user_epic_id)
        );
        CREATE TABLE IF NOT EXISTS gift_logs (
            id SERIAL PRIMARY KEY,
            sender_epic_id TEXT NOT NULL,
            receiver_epic_id TEXT NOT NULL,
            item_name TEXT,
            sent_at TIMESTAMPTZ DEFAULT NOW()
        );
        CREATE INDEX IF NOT EXISTS idx_gift_logs_sender_time ON gift_logs (sender_epic_id, sent_at);
    """)
    await db_pool.execute(
        "INSERT INTO settings (key, value) VALUES ('vbuck_per_coin', $1) ON CONFLICT DO NOTHING",
        str(BOT_CONFIG["VBUCK_PER_COIN"])
    )
    await db_pool.execute(
        "INSERT INTO settings (key, value) VALUES ('eur_per_coin', $1) ON CONFLICT DO NOTHING",
        str(BOT_CONFIG["EUR_PER_COIN"])
    )
    if BOT_CONFIG["LOG_CHANNEL_ID"]:
        await db_pool.execute(
            "INSERT INTO settings (key, value) VALUES ('log_channel_id', $1) ON CONFLICT DO NOTHING",
            str(BOT_CONFIG["LOG_CHANNEL_ID"])
        )


async def get_setting(key: str, default: str) -> str:
    row = await db_pool.fetchrow("SELECT value FROM settings WHERE key = $1", key)
    return row["value"] if row else default


async def set_setting(key: str, value: str):
    await db_pool.execute(
        "INSERT INTO settings (key, value) VALUES ($1, $2) ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value",
        key, value
    )


async def get_log_channel() -> discord.TextChannel | None:
    raw_id = await get_setting("log_channel_id", str(BOT_CONFIG["LOG_CHANNEL_ID"]))
    if raw_id and raw_id.isdigit() and int(raw_id) > 0:
        ch = bot.get_channel(int(raw_id))
        if not ch:
            try:
                ch = await bot.fetch_channel(int(raw_id))
            except Exception:
                ch = None
        return ch
    return None


async def friend_request_worker():
    while True:
        client, target_id = await friend_queue.get()
        try:
            if client.is_ready():
                if client.has_friend(target_id):
                    await db_pool.execute(
                        "INSERT INTO friendships (bot_epic_id, user_epic_id) VALUES ($1, $2) ON CONFLICT DO NOTHING",
                        client.user.id, target_id
                    )
                else:
                    await client.add_friend(target_id)
                await asyncio.sleep(2.5)
        except Exception as e:
            print(f"Avviso coda amicizie ({getattr(client.user, 'display_name', 'bot')}): {e}")
        finally:
            friend_queue.task_done()


# ==========================================
# 6. GESTIONE CLIENT MULTI-ACCOUNT & SYNC AUTO
# ==========================================
async def sync_all_registered_users_to_client(client: rebootpy.Client):
    """Invia automaticamente la richiesta d'amicizia a tutti gli utenti già nel DB."""
    rows = await db_pool.fetch("SELECT DISTINCT epic_id FROM users WHERE epic_id IS NOT NULL")
    for row in rows:
        target_epic_id = row["epic_id"]
        if client.has_friend(target_epic_id):
            await db_pool.execute(
                "INSERT INTO friendships (bot_epic_id, user_epic_id) VALUES ($1, $2) ON CONFLICT DO NOTHING",
                client.user.id, target_epic_id
            )
        else:
            await friend_queue.put((client, target_epic_id))


async def start_fn_client(auth_details: dict):
    acc_id = auth_details.get("account_id")
    if acc_id in fn_clients or acc_id in starting_accounts:
        return
    starting_accounts.add(acc_id)
    client = rebootpy.Client(
        auth=rebootpy.AdvancedAuth(
            prompt_authorization_code=False,
            delete_existing_device_auths=False,
            **auth_details
        )
    )

    @client.event
    async def event_device_auth_generate(details):
        enc = encrypt_auth(details)
        await db_pool.execute(
            """
            INSERT INTO bot_accounts (epic_id, display_name, device_auth_enc)
            VALUES ($1, $2, $3)
            ON CONFLICT (epic_id) DO UPDATE SET device_auth_enc = EXCLUDED.device_auth_enc, display_name = EXCLUDED.display_name
            """,
            details["account_id"], client.user.display_name, enc
        )

    @client.event
    async def event_friend_request(request):
        await request.accept()
        await db_pool.execute(
            "INSERT INTO friendships (bot_epic_id, user_epic_id) VALUES ($1, $2) ON CONFLICT DO NOTHING",
            client.user.id, request.id
        )

    @client.event
    async def event_friend_add(friend):
        await db_pool.execute(
            "INSERT INTO friendships (bot_epic_id, user_epic_id) VALUES ($1, $2) ON CONFLICT DO NOTHING",
            client.user.id, friend.id
        )

    @client.event
    async def event_ready():
        starting_accounts.discard(client.user.id)
        fn_clients[client.user.id] = client
        for friend_id in client.friends:
            await db_pool.execute(
                "INSERT INTO friendships (bot_epic_id, user_epic_id) VALUES ($1, $2) ON CONFLICT DO NOTHING",
                client.user.id, friend_id
            )
        await sync_all_registered_users_to_client(client)
        print(f"Account Fornitore Online e Sincronizzato: {client.user.display_name}")

    asyncio.create_task(client.start())


async def get_gifts_sent_last_24h(sender_epic_id: str) -> int:
    row = await db_pool.fetchrow(
        "SELECT COUNT(*) AS total FROM gift_logs WHERE sender_epic_id = $1 AND sent_at >= NOW() - INTERVAL '24 hours'",
        sender_epic_id
    )
    return row["total"] if row else 0


async def is_friend_eligible_48h(bot_epic_id: str, user_epic_id: str) -> bool:
    row = await db_pool.fetchrow(
        """
        SELECT 1 FROM friendships
        WHERE bot_epic_id = $1 AND user_epic_id = $2
        AND added_at <= NOW() - INTERVAL '48 hours'
        """,
        bot_epic_id, user_epic_id
    )
    return row is not None


async def get_account_vbucks(client: rebootpy.Client) -> int:
    url = f"https://fortnite-public-service-prod11.ol.epicgames.com/fortnite/api/game/v2/profile/{client.user.id}/client/QueryProfile?profileId=common_core"
    headers = {"Authorization": f"Bearer {client.http.access_token}", "Content-Type": "application/json"}
    async with aiohttp.ClientSession() as session:
        async with session.post(url, headers=headers, json={}) as resp:
            if resp.status != 200:
                return 0
            data = await resp.json()
            items = data.get("profileChanges", [{}])[0].get("profile", {}).get("items", {})
            return sum(i.get("quantity", 0) for i in items.values() if i.get("templateId", "").startswith("Currency:Mtx"))


async def find_best_account_for_gift(target_epic_id: str, required_vbucks: int):
    candidates = []
    for epic_id, client in fn_clients.items():
        if not client.is_ready() or not client.has_friend(target_epic_id):
            continue
        if not await is_friend_eligible_48h(epic_id, target_epic_id):
            continue
        if await get_gifts_sent_last_24h(epic_id) >= 5:
            continue
        vbucks = await get_account_vbucks(client)
        if vbucks >= required_vbucks:
            candidates.append((vbucks, client))
        await asyncio.sleep(0.4)
    if not candidates:
        return None, 0
    candidates.sort(key=lambda x: x[0])
    return candidates[0][1], candidates[0][0]


# ==========================================
# 7. DATABASE UTENTI, SHOP, LOG & TRANSCRIPT
# ==========================================
async def get_user_data(discord_id: int):
    await db_pool.execute("INSERT INTO users (discord_id) VALUES ($1) ON CONFLICT DO NOTHING", discord_id)
    return await db_pool.fetchrow(
        "SELECT epic_id, epic_name, balance, COALESCE(lang, 'it') AS lang FROM users WHERE discord_id = $1",
        discord_id
    )


async def get_cached_shop_items():
    now = time.time()
    if shop_cache["items"] and (now - shop_cache["timestamp"] < BOT_CONFIG["SHOP_CACHE_SECONDS"]):
        return shop_cache["items"]
    items = []
    async with aiohttp.ClientSession() as session:
        async with session.get("https://fortnite-api.com/v2/shop") as resp:
            if resp.status == 200:
                data = await resp.json()
                for entry in data.get("data", {}).get("entries", []):
                    if entry.get("giftable") and entry.get("finalPrice", 0) > 0:
                        br_items = entry.get("brItems", [])
                        name = br_items[0]["name"] if br_items else entry.get("devName", "Oggetto Negozio")
                        items.append({
                            "name": name[:50],
                            "vbucks": entry["finalPrice"],
                            "offerId": entry["offerId"]
                        })
    if items:
        shop_cache["items"] = items
        shop_cache["timestamp"] = now
    return items


def parse_btn_emoji(key: str):
    val = EMOJIS[key]
    return discord.PartialEmoji.from_str(val) if val.startswith("<") else val


async def log_gift_purchase(
    buyer: discord.User | discord.Member,
    epic_name: str,
    epic_id: str,
    item_name: str,
    nova_cost: int,
    vbuck_cost: int,
    sender_name: str,
    remaining_balance: int
):
    log_channel = await get_log_channel()
    if not log_channel:
        return
    embed = discord.Embed(
        title=f"{EMOJIS['gift']} Nuovo Acquisto / Regalo Riscattato",
        color=discord.Color.brand_green(),
        timestamp=datetime.now(timezone.utc)
    )
    embed.add_field(name="Acquirente Discord", value=f"{buyer.mention} ({buyer.id})", inline=True)
    embed.add_field(name="Destinatario Epic", value=f"{epic_name} ({epic_id})", inline=True)
    embed.add_field(name="Oggetto Riscattato", value=f"{item_name}", inline=False)
    embed.add_field(name="Costo Pagato", value=f"{EMOJIS['coin']} {nova_cost} Nova Coin ({EMOJIS['vbuck']} {vbuck_cost} V-Bucks)", inline=True)
    embed.add_field(name="Saldo Residuo", value=f"{EMOJIS['coin']} {remaining_balance} Nova Coin", inline=True)
    embed.add_field(name="Account Speditore", value=f"{sender_name}", inline=True)
    await log_channel.send(embed=embed)


async def generate_and_send_transcript(channel: discord.TextChannel, buyer_id: int | None, closed_by: discord.Member, status_label: str):
    lines = [
        "==========================================",
        f"TRANSCRIPT TICKET: #{channel.name}",
        f"STATO FINALE: {status_label}",
        f"CHIUSO DA: {closed_by} ({closed_by.id})",
        f"DATA CHIUSURA: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S')} UTC",
        "==========================================\n"
    ]
    async for msg in channel.history(limit=500, oldest_first=True):
        ts = msg.created_at.strftime("%Y-%m-%d %H:%M:%S")
        content = msg.content or ""
        if msg.embeds:
            for emb in msg.embeds:
                if emb.title:
                    content += f"\n[Embed Title: {emb.title}]"
                if emb.description:
                    content += f"\n[Embed Desc:\n{emb.description}\n]"
        if msg.attachments:
            urls = ", ".join(a.url for a in msg.attachments)
            content += f"\n[Allegati: {urls}]"
        lines.append(f"[{ts}] {msg.author} ({msg.author.id}): {content.strip()}")
    transcript_text = "\n".join(lines)
    filename = f"transcript-{channel.name}.txt"
    if buyer_id:
        user_row = await get_user_data(buyer_id)
        lang = user_row["lang"] if user_row else "it"
        target_user = channel.guild.get_member(buyer_id)
        if not target_user:
            try:
                target_user = await bot.fetch_user(buyer_id)
            except Exception:
                target_user = None
        if target_user:
            try:
                dm_file = discord.File(io.BytesIO(transcript_text.encode("utf-8")), filename=filename)
                await target_user.send(content=t(lang, "transcript_dm", channel=channel.name), file=dm_file)
            except Exception:
                pass
    log_channel = await get_log_channel()
    if log_channel:
        log_embed = discord.Embed(
            title=f"📄 Transcript Ticket Chiuso: #{channel.name}",
            description=(
                f"Stato: {status_label}\n"
                f"Acquirente: <@{buyer_id}> ({buyer_id})\n"
                f"Chiuso da: {closed_by.mention}"
            ),
            color=discord.Color.blurple(),
            timestamp=datetime.now(timezone.utc)
        )
        log_file = discord.File(io.BytesIO(transcript_text.encode("utf-8")), filename=filename)
        await log_channel.send(embed=log_embed, file=log_file)


# ==========================================
# 8. INTERFACCE GRAFICHE: TICKET, MODAL & SHOP
# ==========================================
class TicketControlView(ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    def _extract_ticket_info(self, message: discord.Message):
        if not message.embeds:
            return None, None
        desc = message.embeds[0].description or ""
        uid_match = re.search(r"`(\d+)`", desc)
        coins_match = re.search(r"(\d+)\s+Nova Coins?", desc)
        uid = int(uid_match.group(1)) if uid_match else None
        coins = int(coins_match.group(1)) if coins_match else None
        return uid, coins

    @ui.button(label="Approva & Accredita", emoji="✅", style=discord.ButtonStyle.success, custom_id="ticket_approve")
    async def approve_btn(self, interaction: discord.Interaction, button: ui.Button):
        if interaction.user.id not in ADMIN_IDS:
            return await interaction.response.send_message("❌ Solo gli amministratori possono approvare i pagamenti.", ephemeral=True)
        target_uid, coins_to_add = self._extract_ticket_info(interaction.message)
        if not target_uid or not coins_to_add:
            return await interaction.response.send_message("❌ Dati utente o coin non trovati nel messaggio.", ephemeral=True)
        await get_user_data(target_uid)
        await db_pool.execute("UPDATE users SET balance = balance + $1 WHERE discord_id = $2", coins_to_add, target_uid)
        for item in self.children:
            item.disabled = True
        await interaction.message.edit(view=self)
        await interaction.response.send_message(t("it", "ticket_approved", coins=coins_to_add, uid=target_uid))
        await generate_and_send_transcript(interaction.channel, target_uid, interaction.user, f"Approvato (+{coins_to_add} Nova Coin)")
        await asyncio.sleep(5)
        try:
            await interaction.channel.delete(reason="Ordine completato e accreditato")
        except Exception:
            pass

    @ui.button(label="Chiudi Ticket", emoji="🔒", style=discord.ButtonStyle.danger, custom_id="ticket_close")
    async def close_btn(self, interaction: discord.Interaction, button: ui.Button):
        target_uid, _ = self._extract_ticket_info(interaction.message)
        for item in self.children:
            item.disabled = True
        await interaction.message.edit(view=self)
        await interaction.response.send_message(t("it", "ticket_closing"))
        await generate_and_send_transcript(interaction.channel, target_uid, interaction.user, "Chiuso manualmente")
        await asyncio.sleep(5)
        try:
            await interaction.channel.delete(reason=f"Ticket chiuso da {interaction.user}")
        except Exception:
            pass


class BuyCoinsModal(ui.Modal):
    def __init__(self, lang: str):
        super().__init__(title=t(lang, "buy_modal_title"))
        self.lang = lang
        self.qty_input = ui.TextInput(
            label=t(lang, "buy_qty_label"),
            placeholder=t(lang, "buy_qty_placeholder"),
            min_length=1,
            max_length=6,
            required=True
        )
        self.method_input = ui.TextInput(
            label=t(lang, "buy_method_label"),
            placeholder=t(lang, "buy_method_placeholder"),
            min_length=2,
            max_length=50,
            required=True
        )
        self.notes_input = ui.TextInput(
            label=t(lang, "buy_notes_label"),
            placeholder=t(lang, "buy_notes_placeholder"),
            style=discord.TextStyle.paragraph,
            max_length=400,
            required=False
        )
        self.add_item(self.qty_input)
        self.add_item(self.method_input)
        self.add_item(self.notes_input)

    async def on_submit(self, interaction: discord.Interaction):
        raw_qty = self.qty_input.value.strip()
        if not raw_qty.isdigit() or int(raw_qty) <= 0:
            return await interaction.response.send_message(t(self.lang, "invalid_qty"), ephemeral=True)
        coins = int(raw_qty)
        eur_rate = float(await get_setting("eur_per_coin", str(BOT_CONFIG["EUR_PER_COIN"])))
        total_price = coins * eur_rate
        method = self.method_input.value.strip()
        notes = self.notes_input.value.strip() or "Nessuna / None"
        guild = interaction.guild
        overwrites = {
            guild.default_role: discord.PermissionOverwrite(read_messages=False),
            interaction.user: discord.PermissionOverwrite(read_messages=True, send_messages=True)
        }
        for admin_id in ADMIN_IDS:
            member = guild.get_member(admin_id)
            if member:
                overwrites[member] = discord.PermissionOverwrite(read_messages=True, send_messages=True)
        safe_name = re.sub(r"[^a-z0-9]", "", interaction.user.name.lower())[:15] or "user"
        channel_name = f"buy-{safe_name}-{str(interaction.user.id)[-4:]}"
        try:
            ticket_channel = await guild.create_text_channel(name=channel_name, overwrites=overwrites)
        except Exception:
            return await interaction.response.send_message(t(self.lang, "ticket_err"), ephemeral=True)
        embed = discord.Embed(
            title=t(self.lang, "ticket_title"),
            description=t(
                self.lang, "ticket_desc",
                mention=interaction.user.mention,
                uid=interaction.user.id,
                coins=coins,
                price=total_price,
                method=method,
                notes=notes
            ),
            color=discord.Color.gold()
        )
        await ticket_channel.send(embed=embed, view=TicketControlView())
        await interaction.response.send_message(t(self.lang, "ticket_created", channel=ticket_channel.mention), ephemeral=True)


class ShopItemSelect(ui.Select):
    def __init__(self, page_items, rate: int, lang: str):
        self.lang = lang
        options = []
        for item in page_items:
            nova_price = max(1, round(item["vbucks"] / rate))
            options.append(discord.SelectOption(
                label=f"{item['name']} ({nova_price} Nova Coin)",
                description=f"{item['vbucks']} V-Bucks",
                emoji=parse_btn_emoji("gift"),
                value=f"{item['offerId']}|{item['vbucks']}|{nova_price}|{item['name']}"
            ))
        super().__init__(placeholder=t(lang, "shop_placeholder"), options=options)

    async def callback(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        offer_id, vbuck_price, nova_price, item_name = self.values[0].split("|")
        vbuck_price, nova_price = int(vbuck_price), int(nova_price)
        user_row = await get_user_data(interaction.user.id)
        lang = user_row["lang"]
        if not user_row["epic_id"]:
            return await interaction.followup.send(t(lang, "must_link"), ephemeral=True)
        best_client, _ = await find_best_account_for_gift(user_row["epic_id"], vbuck_price)
        if not best_client:
            return await interaction.followup.send(t(lang, "no_avail_acc"), ephemeral=True)
        deducted = await db_pool.fetchrow(
            "UPDATE users SET balance = balance - $1 WHERE discord_id = $2 AND balance >= $1 RETURNING balance",
            nova_price, interaction.user.id
        )
        if not deducted:
            return await interaction.followup.send(
                t(lang, "no_balance", bal=user_row["balance"], cost=nova_price),
                ephemeral=True
            )
        remaining_balance = deducted["balance"]
        url = f"https://fortnite-public-service-prod11.ol.epicgames.com/fortnite/api/game/v2/profile/{best_client.user.id}/client/GiftCatalogEntry?profileId=common_core"
        headers = {"Authorization": f"Bearer {best_client.http.access_token}", "Content-Type": "application/json"}
        payload = {
            "offerId": offer_id,
            "currency": "MtxCurrency",
            "currencySubType": "",
            "expectedTotalPrice": vbuck_price,
            "gameContext": "",
            "receiverAccountIds": [user_row["epic_id"]],
            "giftWrapTemplateId": "GiftBox:gb_default",
            "personalMessage": BOT_CONFIG["GIFT_MESSAGE"].format(item=item_name)
        }
        try:
            async with aiohttp.ClientSession() as session:
                async with session.post(url, headers=headers, json=payload) as resp:
                    data = await resp.json()
                    if resp.status == 200:
                        await db_pool.execute(
                            "INSERT INTO gift_logs (sender_epic_id, receiver_epic_id, item_name) VALUES ($1, $2, $3)",
                            best_client.user.id, user_row["epic_id"], item_name
                        )
                        await log_gift_purchase(
                            buyer=interaction.user,
                            epic_name=user_row["epic_name"],
                            epic_id=user_row["epic_id"],
                            item_name=item_name,
                            nova_cost=nova_price,
                            vbuck_cost=vbuck_price,
                            sender_name=best_client.user.display_name,
                            remaining_balance=remaining_balance
                        )
                        embed = discord.Embed(
                            description=t(lang, "gift_sent", item=item_name, epic=user_row["epic_name"], sender=best_client.user.display_name),
                            color=discord.Color.brand_green()
                        )
                        return await interaction.followup.send(embed=embed, ephemeral=True)
                    err = data.get("errorMessage", "Unknown error")
                    raise RuntimeError(err)
        except Exception as e:
            await db_pool.execute("UPDATE users SET balance = balance + $1 WHERE discord_id = $2", nova_price, interaction.user.id)
            await interaction.followup.send(t(lang, "epic_err", err=str(e)), ephemeral=True)


class PaginatedShopView(ui.View):
    def __init__(self, items, rate: int, lang: str, page: int = 0):
        super().__init__(timeout=180)
        self.items = items
        self.rate = rate
        self.lang = lang
        self.per_page = 25
        self.total_pages = max(1, math.ceil(len(items) / self.per_page))
        self.page = max(0, min(page, self.total_pages - 1))
        self.update_components()

    def update_components(self):
        self.clear_items()
        start = self.page * self.per_page
        end = start + self.per_page
        page_items = self.items[start:end]
        self.add_item(ShopItemSelect(page_items, self.rate, self.lang))
        if self.total_pages > 1:
            prev_btn = ui.Button(label="⬅️", style=discord.ButtonStyle.secondary, disabled=(self.page == 0), row=1)
            page_indicator = ui.Button(label=f"{self.page + 1}/{self.total_pages}", style=discord.ButtonStyle.secondary, disabled=True, row=1)
            next_btn = ui.Button(label="➡️", style=discord.ButtonStyle.secondary, disabled=(self.page >= self.total_pages - 1), row=1)

            async def prev_callback(interaction: discord.Interaction):
                self.page -= 1
                self.update_components()
                await interaction.response.edit_message(
                    content=t(self.lang, "shop_header", page=self.page + 1, total=self.total_pages, rate=self.rate),
                    view=self
                )

            async def next_callback(interaction: discord.Interaction):
                self.page += 1
                self.update_components()
                await interaction.response.edit_message(
                    content=t(self.lang, "shop_header", page=self.page + 1, total=self.total_pages, rate=self.rate),
                    view=self
                )

            prev_btn.callback = prev_callback
            next_btn.callback = next_callback
            self.add_item(prev_btn)
            self.add_item(page_indicator)
            self.add_item(next_btn)


# ==========================================
# 9. MODALI ACCOUNT & PANNELLO PRINCIPALE
# ==========================================
class AddAccountModal(ui.Modal, title="Collega Account Fornitore Epic"):
    auth_code = ui.TextInput(
        label="Authorization Code (32 caratteri)",
        placeholder="Incolla qui il codice ottenuto da Epic Games...",
        min_length=32,
        max_length=32,
        required=True
    )

    async def on_submit(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        code = self.auth_code.value.strip()
        try:
            temp_client = rebootpy.Client(auth=rebootpy.AuthorizationCodeAuth(code=code))

            @temp_client.event
            async def event_device_auth_generate(details):
                enc = encrypt_auth(details)
                await db_pool.execute(
                    """
                    INSERT INTO bot_accounts (epic_id, display_name, device_auth_enc)
                    VALUES ($1, $2, $3)
                    ON CONFLICT (epic_id) DO UPDATE SET device_auth_enc = EXCLUDED.device_auth_enc, display_name = EXCLUDED.display_name
                    """,
                    details["account_id"], temp_client.user.display_name, enc
                )

            @temp_client.event
            async def event_ready():
                vb = await get_account_vbucks(temp_client)
                epic_id = temp_client.user.id
                disp_name = temp_client.user.display_name
                await temp_client.close()
                await interaction.followup.send(
                    f"{EMOJIS['check']} Account {disp_name} cifrato, salvato e sincronizzato con tutti gli utenti! Saldo: {vb:,} V-Bucks.",
                    ephemeral=True
                )
                row = await db_pool.fetchrow("SELECT device_auth_enc FROM bot_accounts WHERE epic_id = $1", epic_id)
                if row:
                    await start_fn_client(decrypt_auth(row["device_auth_enc"]))

            asyncio.create_task(temp_client.start())
        except Exception as e:
            await interaction.followup.send(f"{EMOJIS['cross']} Errore autenticazione: {e}", ephemeral=True)


class LanguageSelect(ui.Select):
    def __init__(self):
        options = [
            discord.SelectOption(label="Italiano", value="it", emoji="🇮🇹"),
            discord.SelectOption(label="English", value="en", emoji="🇬🇧"),
            discord.SelectOption(label="Español", value="es", emoji="🇪🇸"),
        ]
        super().__init__(placeholder="Choose your language / Scegli la lingua...", options=options)

    async def callback(self, interaction: discord.Interaction):
        lang = self.values[0]
        await get_user_data(interaction.user.id)
        await db_pool.execute("UPDATE users SET lang = $1 WHERE discord_id = $2", lang, interaction.user.id)
        await interaction.response.send_message(t(lang, "lang_updated"), ephemeral=True)


class LinkEpicModal(ui.Modal):
    def __init__(self, lang: str):
        super().__init__(title=t(lang, "modal_title"))
        self.lang = lang
        self.epic_username = ui.TextInput(
            label=t(lang, "modal_label"),
            placeholder=t(lang, "modal_placeholder"),
            required=True
        )
        self.add_item(self.epic_username)

    async def on_submit(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        if not fn_clients:
            return await interaction.followup.send(t(self.lang, "no_bots"), ephemeral=True)
        first_client = next(iter(fn_clients.values()))
        user = await first_client.fetch_user(self.epic_username.value.strip())
        if not user:
            return await interaction.followup.send(t(self.lang, "user_not_found"), ephemeral=True)
        for client in fn_clients.values():
            await friend_queue.put((client, user.id))
        await db_pool.execute("INSERT INTO users (discord_id) VALUES ($1) ON CONFLICT DO NOTHING", interaction.user.id)
        await db_pool.execute(
            "UPDATE users SET epic_id = $1, epic_name = $2 WHERE discord_id = $3",
            user.id, user.display_name, interaction.user.id
        )
        await interaction.followup.send(
            t(self.lang, "linked_ok", epic=user.display_name, count=len(fn_clients)),
            ephemeral=True
        )


class MainPanelView(ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @ui.button(label="Saldo / Balance", emoji=parse_btn_emoji("profile"), style=discord.ButtonStyle.secondary, custom_id="nova_profile", row=0)
    async def profile_btn(self, interaction: discord.Interaction, button: ui.Button):
        user_row = await get_user_data(interaction.user.id)
        lang = user_row["lang"]
        embed = discord.Embed(title=t(lang, "profile_title", user=interaction.user.display_name), color=discord.Color.blurple())
        embed.add_field(name=t(lang, "profile_bal"), value=f"{user_row['balance']} Nova Coin", inline=True)
        embed.add_field(name=t(lang, "profile_epic"), value=f"{user_row['epic_name']}" if user_row["epic_name"] else t(lang, "not_linked"), inline=True)
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @ui.button(label="Collega / Link Epic", emoji=parse_btn_emoji("link"), style=discord.ButtonStyle.primary, custom_id="nova_link", row=0)
    async def link_btn(self, interaction: discord.Interaction, button: ui.Button):
        user_row = await get_user_data(interaction.user.id)
        await interaction.response.send_modal(LinkEpicModal(user_row["lang"]))

    @ui.button(label="Compra / Buy Coins", emoji=parse_btn_emoji("shop"), style=discord.ButtonStyle.success, custom_id="nova_buy", row=1)
    async def buy_btn(self, interaction: discord.Interaction, button: ui.Button):
        user_row = await get_user_data(interaction.user.id)
        await interaction.response.send_modal(BuyCoinsModal(user_row["lang"]))

    @ui.button(label="Negozio / Shop", emoji=parse_btn_emoji("gift"), style=discord.ButtonStyle.danger, custom_id="nova_shop", row=1)
    async def shop_btn(self, interaction: discord.Interaction, button: ui.Button):
        await interaction.response.defer(ephemeral=True)
        user_row = await get_user_data(interaction.user.id)
        lang = user_row["lang"]
        rate = int(await get_setting("vbuck_per_coin", str(BOT_CONFIG["VBUCK_PER_COIN"])))
        items = await get_cached_shop_items()
        if not items:
            return await interaction.followup.send(t(lang, "shop_err"), ephemeral=True)
        view = PaginatedShopView(items, rate, lang, page=0)
        await interaction.followup.send(
            t(lang, "shop_header", page=1, total=view.total_pages, rate=rate),
            view=view,
            ephemeral=True
        )

    @ui.button(label="🌐", style=discord.ButtonStyle.secondary, custom_id="nova_lang", row=1)
    async def lang_btn(self, interaction: discord.Interaction, button: ui.Button):
        view = ui.View()
        view.add_item(LanguageSelect())
        await interaction.response.send_message("🌐 Select your language / Seleziona la tua lingua / Selecciona tu idioma:", view=view, ephemeral=True)


# ==========================================
# 10. INIZIALIZZAZIONE BOT & SLASH COMMANDS (/)
# ==========================================
intents = discord.Intents.default()
intents.members = True


class NovaBot(commands.Bot):
    def __init__(self):
        super().__init__(command_prefix="/", intents=intents)

    async def setup_hook(self):
        global db_pool
        db_pool = await asyncpg.create_pool(DATABASE_URL, statement_cache_size=0)
        await init_database_schema()
        asyncio.create_task(friend_request_worker())
        rows = await db_pool.fetch("SELECT device_auth_enc FROM bot_accounts")
        for row in rows:
            try:
                auth_data = decrypt_auth(row["device_auth_enc"])
                await start_fn_client(auth_data)
                await asyncio.sleep(1.5)
            except Exception as e:
                print(f"Errore decifratura account salvato: {e}")
        self.add_view(MainPanelView())
        self.add_view(TicketControlView())
        await self.tree.sync()


bot = NovaBot()


def is_admin():
    async def predicate(interaction: discord.Interaction) -> bool:
        if interaction.user.id not in ADMIN_IDS:
            await interaction.response.send_message(f"{EMOJIS['cross']} Non hai i permessi per usare questo comando.", ephemeral=True)
            return False
        return True
    return app_commands.check(predicate)


@bot.tree.command(name="pannello", description="Pubblica il pannello principale di Nova Shop")
@app_commands.describe(lingua="Lingua iniziale del pannello (it, en, es)")
@app_commands.choices(lingua=[
    app_commands.Choice(name="Italiano", value="it"),
    app_commands.Choice(name="English", value="en"),
    app_commands.Choice(name="Español", value="es")
])
@is_admin()
async def slash_panel(interaction: discord.Interaction, lingua: str = "it"):
    embed = discord.Embed(
        title=t(lingua, "panel_title"),
        description=t(lingua, "panel_desc"),
        color=BOT_CONFIG["PANEL_COLOR_HEX"]
    )
    embed.set_footer(text=t(lingua, "panel_footer"))
    await interaction.channel.send(embed=embed, view=MainPanelView())
    await interaction.response.send_message(f"{EMOJIS['check']} Pannello pubblicato!", ephemeral=True)


@bot.tree.command(name="addaccount", description="Collega in modo privato un nuovo account Epic Games fornitore")
@is_admin()
async def slash_add_account(interaction: discord.Interaction):
    await interaction.response.send_modal(AddAccountModal())


@bot.tree.command(name="accounts", description="Mostra il saldo V-Bucks e i regali 24h di tutti gli account collegati")
@is_admin()
async def slash_list_accounts(interaction: discord.Interaction):
    await interaction.response.defer(ephemeral=True)
    if not fn_clients:
        return await interaction.followup.send(f"{EMOJIS['cross']} Nessun account collegato.", ephemeral=True)
    embed = discord.Embed(title=f"{EMOJIS['crown']} Stato Account Fornitori", color=discord.Color.green())
    total_vb = 0
    for epic_id, client in fn_clients.items():
        if client.is_ready():
            vb = await get_account_vbucks(client)
            gifts_today = await get_gifts_sent_last_24h(epic_id)
            total_vb += vb
            embed.add_field(
                name=f"{EMOJIS['sparkle']} {client.user.display_name}",
                value=f"{EMOJIS['vbuck']} {vb:,} V-Bucks • {EMOJIS['gift']} Regali 24h: {gifts_today}/5 • Amici: {len(client.friends)}",
                inline=False
            )
            await asyncio.sleep(0.4)
    embed.set_footer(text=f"Totale V-Bucks disponibili: {total_vb:,}")
    await interaction.followup.send(embed=embed, ephemeral=True)


@bot.tree.command(name="setlog", description="Imposta il canale per i transcript e i log di acquisto")
@app_commands.describe(canale="Seleziona il canale testuale dei log")
@is_admin()
async def slash_set_log(interaction: discord.Interaction, canale: discord.TextChannel):
    await set_setting("log_channel_id", str(canale.id))
    await interaction.response.send_message(f"{EMOJIS['check']} Canale log impostato su {canale.mention}!", ephemeral=True)


@bot.tree.command(name="setprice", description="Imposta il prezzo in Euro per 1 Nova Coin")
@app_commands.describe(euro="Prezzo in Euro (es. 0.65)")
@is_admin()
async def slash_set_price(interaction: discord.Interaction, euro: float):
    await set_setting("eur_per_coin", str(euro))
    await interaction.response.send_message(f"{EMOJIS['check']} Prezzo aggiornato: 1 Nova Coin = €{euro:.2f}.", ephemeral=True)


@bot.tree.command(name="setrate", description="Imposta quanti V-Bucks vale 1 Nova Coin nello shop")
@app_commands.describe(vbucks="Quantità di V-Bucks per 1 Nova Coin (es. 100)")
@is_admin()
async def slash_set_rate(interaction: discord.Interaction, vbucks: int):
    await set_setting("vbuck_per_coin", str(vbucks))
    await interaction.response.send_message(f"{EMOJIS['check']} Tasso shop aggiornato: {vbucks} V-Bucks = 1 Nova Coin.", ephemeral=True)


@bot.tree.command(name="addcoins", description="Aggiungi Nova Coin al saldo di un utente")
@app_commands.describe(utente="Utente Discord", quantita="Numero di Nova Coin da aggiungere")
@is_admin()
async def slash_add_coins(interaction: discord.Interaction, utente: discord.Member, quantita: int):
    await get_user_data(utente.id)
    await db_pool.execute("UPDATE users SET balance = balance + $1 WHERE discord_id = $2", quantita, utente.id)
    await interaction.response.send_message(f"{EMOJIS['check']} Aggiunti {quantita} Nova Coin a {utente.mention}!", ephemeral=True)


@bot.tree.command(name="removecoins", description="Rimuovi Nova Coin dal saldo di un utente")
@app_commands.describe(utente="Utente Discord", quantita="Numero di Nova Coin da rimuovere")
@is_admin()
async def slash_remove_coins(interaction: discord.Interaction, utente: discord.Member, quantita: int):
    await get_user_data(utente.id)
    await db_pool.execute("UPDATE users SET balance = GREATEST(0, balance - $1) WHERE discord_id = $2", quantita, utente.id)
    await interaction.response.send_message(f"{EMOJIS['check']} Rimossi {quantita} Nova Coin a {utente.mention}!", ephemeral=True)


if __name__ == "__main__":
    Thread(target=run_flask, daemon=True).start()
    bot.run(DISCORD_TOKEN)