# bot.py
# Python 3.10+ | pip install -r requirements.txt
# Webhook-ready Telegram bot (python-telegram-bot v21)
import asyncio
import csv
import os
import re
from datetime import datetime
from dotenv import load_dotenv
from telegram import (
    Update, ReplyKeyboardMarkup, ReplyKeyboardRemove, KeyboardButton, Document, PhotoSize
)
from telegram.ext import (
    Application, CommandHandler, MessageHandler, ConversationHandler,
    ContextTypes, filters
)

load_dotenv()
BOT_TOKEN = os.getenv("BOT_TOKEN")
ADMIN_CHAT_ID = int(os.getenv("ADMIN_CHAT_ID", "0"))
DATA_FILE = os.getenv("DATA_FILE", "submissions.csv")

# Webhook config
USE_WEBHOOK = os.getenv("USE_WEBHOOK", "1") == "1"  # default to webhook for Render
PORT = int(os.getenv("PORT", "8000"))
WEBHOOK_SECRET = os.getenv("WEBHOOK_SECRET", "supersecret")
WEBHOOK_URL = os.getenv("WEBHOOK_URL")  # e.g., https://your-service.onrender.com/webhook

# UI
BTN_REFUND = "Возврат налога"
BTN_SELFEMP = "для самозанятых"
MAIN_KB = ReplyKeyboardMarkup([[KeyboardButton(BTN_REFUND)], [KeyboardButton(BTN_SELFEMP)]], resize_keyboard=True)

# States
NAME, SURNAME, EMAIL, PHONE, PAYSLIP = range(5)
EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
PHONE_RE = re.compile(r"^[+()\d\s-]{6,}$")

def ensure_csv_header():
    if not os.path.exists(DATA_FILE):
        with open(DATA_FILE, "w", newline="", encoding="utf-8") as f:
            csv.writer(f).writerow(["timestamp", "tg_user_id", "name", "surname", "email", "phone", "payslip_file_id"])

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    ensure_csv_header()
    text = (
        "Привет! 👋 Я бот сервиса по налогам и учёту.\n\n"
        f"• {BTN_REFUND} — бесплатная проверка возврата налога\n"
        f"• {BTN_SELFEMP} — помощь для самозанятых\n\n"
        "В любой момент /cancel."
    )
    await update.message.reply_text(text, reply_markup=MAIN_KB)

async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("Ок, отменил. Жмите кнопку ниже для продолжения.", reply_markup=MAIN_KB)
    return ConversationHandler.END

# Refund flow
async def refund_entry(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Отлично! Начнём бесплатную проверку возврата налога. ✍️\n\n"
        "1/5 👉 Ваше *Имя*.", reply_markup=ReplyKeyboardRemove(), parse_mode="Markdown"
    )
    context.user_data["form"] = {}
    return NAME

async def ask_surname(update: Update, context: ContextTypes.DEFAULT_TYPE):
    name = (update.message.text or "").strip()
    if not name:
        await update.message.reply_text("Имя не распознано. Укажите *Имя*.")
        return NAME
    context.user_data["form"]["name"] = name
    await update.message.reply_text("2/5 👉 *Фамилия*?", parse_mode="Markdown")
    return SURNAME

async def ask_email(update: Update, context: ContextTypes.DEFAULT_TYPE):
    surname = (update.message.text or "").strip()
    if not surname:
        await update.message.reply_text("Укажите *Фамилию*.")
        return SURNAME
    context.user_data["form"]["surname"] = surname
    await update.message.reply_text("3/5 👉 *E-mail* для связи.", parse_mode="Markdown")
    return EMAIL

async def ask_phone(update: Update, context: ContextTypes.DEFAULT_TYPE):
    email = (update.message.text or "").strip()
    if not EMAIL_RE.match(email):
        await update.message.reply_text("Хм, e-mail странный. Пример: name@example.com — попробуйте ещё раз.")
        return EMAIL
    context.user_data["form"]["email"] = email
    await update.message.reply_text("4/5 👉 Ваш *телефон* (можно с +49).", parse_mode="Markdown")
    return PHONE

async def ask_payslip(update: Update, context: ContextTypes.DEFAULT_TYPE):
    phone = (update.message.text or "").strip()
    if not PHONE_RE.match(phone):
        await update.message.reply_text("Телефон выглядит необычно. Разрешены цифры, пробелы, +, -, (). Попробуйте снова.")
        return PHONE
    context.user_data["form"]["phone"] = phone
    await update.message.reply_text(
        "5/5 👉 Загрузите *последнюю зарплатную ведомость* (PDF/JPG/PNG).",
        parse_mode="Markdown"
    )
    return PAYSLIP

async def finalize_refund(update: Update, context: ContextTypes.DEFAULT_TYPE):
    form = context.user_data.get("form", {})
    payslip_file_id = None
    if update.message.document and isinstance(update.message.document, Document):
        payslip_file_id = update.message.document.file_id
    elif update.message.photo and isinstance(update.message.photo[-1], PhotoSize):
        payslip_file_id = update.message.photo[-1].file_id
    else:
        await update.message.reply_text("Нужен файл или фото ведомости (PDF/JPG/PNG).")
        return PAYSLIP

    form["payslip_file_id"] = payslip_file_id

    ensure_csv_header()
    with open(DATA_FILE, "a", newline="", encoding="utf-8") as f:
        csv.writer(f).writerow([
            datetime.utcnow().isoformat(),
            update.effective_user.id,
            form.get("name",""),
            form.get("surname",""),
            form.get("email",""),
            form.get("phone",""),
            form.get("payslip_file_id",""),
        ])

    summary = (
        "🆕 Новая заявка: Возврат налога\n"
        f"Имя: {form.get('name')}\nФамилия: {form.get('surname')}\n"
        f"E-mail: {form.get('email')}\nТелефон: {form.get('phone')}\nTG User ID: {update.effective_user.id}"
    )
    if ADMIN_CHAT_ID:
        try:
            await context.bot.send_message(chat_id=ADMIN_CHAT_ID, text=summary)
            if update.message.document:
                await context.bot.send_document(chat_id=ADMIN_CHAT_ID, document=payslip_file_id, caption="Зарплатная ведомость")
            elif update.message.photo:
                await context.bot.send_photo(chat_id=ADMIN_CHAT_ID, photo=payslip_file_id, caption="Зарплатная ведомость (фото)")
        except Exception as e:
            print("ADMIN notify error:", e)

    await update.message.reply_text(
        "Спасибо! ✅ Данные получены. Наш сотрудник свяжется с вами в ближайшее время.",
        reply_markup=MAIN_KB
    )
    context.user_data["form"] = {}
    return ConversationHandler.END

# Self-employed branch
async def self_employed(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = (
        "Привет, самозанятый герой! 💼\n\n"
        "Мы поможем с учётом доходов, налоговыми вопросами и декларациями. "
        "Оставьте ваш вопрос — и наш сотрудник свяжется с вами."
    )
    await update.message.reply_text(text, reply_markup=MAIN_KB)

async def route_buttons(update: Update, context: ContextTypes.DEFAULT_TYPE):
    txt = update.message.text.strip() if update.message and update.message.text else ""
    if txt == BTN_REFUND:
        return await refund_entry(update, context)
    if txt == BTN_SELFEMP:
        return await self_employed(update, context)
    await update.message.reply_text("Выберите действие на клавиатуре ниже или /start для меню.", reply_markup=MAIN_KB)

def build_application():
    app = Application.builder().token(BOT_TOKEN).build()

    refund_conv = ConversationHandler(
        entry_points=[MessageHandler(filters.TEXT & filters.Regex(f"^{BTN_REFUND}$"), refund_entry)],
        states={
            NAME:    [MessageHandler(filters.TEXT & ~filters.COMMAND, ask_surname)],
            SURNAME: [MessageHandler(filters.TEXT & ~filters.COMMAND, ask_email)],
            EMAIL:   [MessageHandler(filters.TEXT & ~filters.COMMAND, ask_phone)],
            PHONE:   [MessageHandler(filters.TEXT & ~filters.COMMAND, ask_payslip)],
            PAYSLIP: [
                MessageHandler((filters.Document.PDF | filters.Document.IMAGE | filters.PHOTO) & ~filters.COMMAND, finalize_refund),
                MessageHandler(filters.ALL & ~filters.COMMAND, lambda u,c: u.message.reply_text("Пришлите файл (PDF/JPG/PNG) или фото ведомости."))
            ],
        },
        fallbacks=[CommandHandler("cancel", cancel)],
        allow_reentry=True
    )

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("cancel", cancel))
    app.add_handler(refund_conv)
    app.add_handler(MessageHandler(filters.TEXT & filters.Regex(f"^{BTN_SELFEMP}$"), self_employed))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, route_buttons))
    return app

async def run_polling(app):
    print("Polling mode...")
    await app.run_polling(close_loop=False)

async def run_webhook(app):
    print(f"Webhook mode on port {PORT}, path /webhook")
    await app.run_webhook(
        listen="0.0.0.0",
        port=PORT,
        secret_token=WEBHOOK_SECRET,
        webhook_url=WEBHOOK_URL,
        allowed_updates=None
    )

if __name__ == "__main__":
    if not BOT_TOKEN:
        raise SystemExit("❌ BOT_TOKEN не задан. Добавьте его в переменные окружения.")
    application = build_application()
    if USE_WEBHOOK:
        asyncio.run(run_webhook(application))
    else:
        asyncio.run(run_polling(application))
