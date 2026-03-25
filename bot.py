import logging
import os
from datetime import datetime, timedelta
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, InputFile
from telegram.ext import (
    Application, CommandHandler, CallbackQueryHandler,
    MessageHandler, filters, ContextTypes, ConversationHandler
)

logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)
logger = logging.getLogger(__name__)

# ======= НАСТРОЙКИ =======
BOT_TOKEN = os.getenv("BOT_TOKEN", "ВАШ_ТОКЕН_ЗДЕСЬ")
ADMIN_CHAT_ID = int(os.getenv("ADMIN_CHAT_ID", "0"))  # Telegram ID администратора

# Состояния разговора
CHOOSING, GET_NAME, GET_PHONE, GET_SERVICE, GET_DATE, WAITING_RESULT_PHONE = range(6)

# Услуги клиники
SERVICES = {
    "therapy": "🩺 Терапевт",
    "cardio": "❤️ Кардиология",
    "neuro": "🧠 Неврология",
    "gynec": "👩 Гинекология",
    "urology": "🔵 Урология",
    "lab": "🔬 Лабораторные анализы",
    "ultrasound": "📡 УЗИ",
    "xray": "☢️ Рентген",
}

CLINIC_INFO = """
🏥 *Центр здоровья УМЕД*

📍 *Адрес:* г. Душанбе, ул. [Адрес клиники]
📞 *Телефон:* +992 [номер телефона]
🌐 *Сайт:* https://loquacious-puppy-b03229.netlify.app

🕐 *Часы работы:*
Пн–Пт: 8:00 – 18:00
Суббота: 9:00 – 15:00
Воскресенье: выходной

💬 Наши специалисты всегда рады помочь!
"""

# Хранилище данных записей (в реальном проекте — база данных)
appointments = {}
pending_results = {}  # phone -> list of file_ids


# ======= ГЛАВНОЕ МЕНЮ =======
def main_menu_keyboard():
    keyboard = [
        [InlineKeyboardButton("📅 Записаться на приём", callback_data="book")],
        [InlineKeyboardButton("📋 Получить результаты анализов", callback_data="results")],
        [InlineKeyboardButton("ℹ️ Информация о клинике", callback_data="info")],
        [InlineKeyboardButton("📞 Связаться с нами", callback_data="contact")],
    ]
    return InlineKeyboardMarkup(keyboard)


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    await update.message.reply_text(
        f"Здравствуйте, {user.first_name}! 👋\n\n"
        f"Добро пожаловать в *Центр здоровья УМЕД* 🏥\n\n"
        f"Чем могу помочь?",
        reply_markup=main_menu_keyboard(),
        parse_mode="Markdown"
    )
    return CHOOSING


async def main_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    await query.edit_message_text(
        "Главное меню — выберите действие:",
        reply_markup=main_menu_keyboard()
    )
    return CHOOSING


# ======= ЗАПИСЬ НА ПРИЁМ =======
async def book_appointment(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    keyboard = []
    for key, name in SERVICES.items():
        keyboard.append([InlineKeyboardButton(name, callback_data=f"service_{key}")])
    keyboard.append([InlineKeyboardButton("🔙 Назад", callback_data="back_main")])

    await query.edit_message_text(
        "📋 *Выберите услугу:*",
        reply_markup=InlineKeyboardMarkup(keyboard),
        parse_mode="Markdown"
    )
    return GET_SERVICE


async def select_service(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    service_key = query.data.replace("service_", "")
    context.user_data["service"] = SERVICES.get(service_key, service_key)

    await query.edit_message_text(
        f"Вы выбрали: *{context.user_data['service']}*\n\n"
        f"Введите ваше *имя и фамилию*:",
        parse_mode="Markdown"
    )
    return GET_NAME


async def get_name(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["name"] = update.message.text.strip()
    await update.message.reply_text(
        f"Отлично, {context.user_data['name']}! 👍\n\n"
        f"Введите ваш *номер телефона* (например: +992901234567):",
        parse_mode="Markdown"
    )
    return GET_PHONE


async def get_phone(update: Update, context: ContextTypes.DEFAULT_TYPE):
    phone = update.message.text.strip()
    context.user_data["phone"] = phone

    # Показываем доступные даты (следующие 5 рабочих дней)
    keyboard = []
    today = datetime.now()
    count = 0
    day = today + timedelta(days=1)
    while count < 5:
        if day.weekday() < 6:  # Пн-Сб
            date_str = day.strftime("%d.%m.%Y")
            day_name = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб"][day.weekday()]
            keyboard.append([InlineKeyboardButton(
                f"📅 {date_str} ({day_name})",
                callback_data=f"date_{date_str}"
            )])
            count += 1
        day += timedelta(days=1)
    keyboard.append([InlineKeyboardButton("🔙 Назад", callback_data="back_main")])

    await update.message.reply_text(
        "Выберите удобную дату:",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )
    return GET_DATE


async def get_date(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    date_str = query.data.replace("date_", "")
    context.user_data["date"] = date_str

    # Сохраняем запись
    user_id = update.effective_user.id
    appointments[user_id] = {
        "name": context.user_data["name"],
        "phone": context.user_data["phone"],
        "service": context.user_data["service"],
        "date": date_str,
        "created_at": datetime.now().strftime("%d.%m.%Y %H:%M"),
        "user_id": user_id,
    }

    # Уведомление пациенту
    await query.edit_message_text(
        f"✅ *Вы успешно записались!*\n\n"
        f"👤 Имя: {context.user_data['name']}\n"
        f"📞 Телефон: {context.user_data['phone']}\n"
        f"🏥 Услуга: {context.user_data['service']}\n"
        f"📅 Дата: {date_str}\n\n"
        f"Администратор свяжется с вами для подтверждения времени.\n"
        f"Ждём вас в УМЕД! 🙏",
        parse_mode="Markdown",
        reply_markup=InlineKeyboardMarkup([
            [InlineKeyboardButton("🏠 В главное меню", callback_data="back_main")]
        ])
    )

    # Уведомление администратору
    if ADMIN_CHAT_ID:
        await context.bot.send_message(
            chat_id=ADMIN_CHAT_ID,
            text=f"🔔 *Новая запись!*\n\n"
                 f"👤 {context.user_data['name']}\n"
                 f"📞 {context.user_data['phone']}\n"
                 f"🏥 {context.user_data['service']}\n"
                 f"📅 {date_str}\n"
                 f"🕐 {appointments[user_id]['created_at']}",
            parse_mode="Markdown"
        )

    return CHOOSING


# ======= РЕЗУЛЬТАТЫ АНАЛИЗОВ =======
async def ask_results(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    await query.edit_message_text(
        "🔬 *Получение результатов анализов*\n\n"
        "Введите номер телефона, который вы указывали при сдаче анализов:",
        parse_mode="Markdown",
        reply_markup=InlineKeyboardMarkup([
            [InlineKeyboardButton("🔙 Назад", callback_data="back_main")]
        ])
    )
    return WAITING_RESULT_PHONE


async def check_results(update: Update, context: ContextTypes.DEFAULT_TYPE):
    phone = update.message.text.strip()

    if phone in pending_results and pending_results[phone]:
        await update.message.reply_text(
            f"✅ Найдено результатов: {len(pending_results[phone])}\n"
            f"Отправляю..."
        )
        for file_id in pending_results[phone]:
            await context.bot.send_document(
                chat_id=update.effective_chat.id,
                document=file_id,
                caption="📋 Результаты анализов — Центр здоровья УМЕД"
            )
        # Очищаем после отправки
        del pending_results[phone]
    else:
        await update.message.reply_text(
            "❌ Результаты по данному номеру не найдены.\n\n"
            "Возможно, они ещё не готовы. Обычно срок готовности:\n"
            "• Общий анализ крови — 1 рабочий день\n"
            "• Биохимия — 1–2 дня\n"
            "• Специальные анализы — 3–5 дней\n\n"
            "📞 Для уточнения позвоните: +992 [номер]",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("🏠 В главное меню", callback_data="back_main")]
            ])
        )

    return CHOOSING


# ======= ИНФОРМАЦИЯ О КЛИНИКЕ =======
async def show_info(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    await query.edit_message_text(
        CLINIC_INFO,
        parse_mode="Markdown",
        reply_markup=InlineKeyboardMarkup([
            [InlineKeyboardButton("🌐 Наш сайт", url="https://loquacious-puppy-b03229.netlify.app")],
            [InlineKeyboardButton("🏠 В главное меню", callback_data="back_main")]
        ])
    )
    return CHOOSING


# ======= СВЯЗАТЬСЯ =======
async def contact(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    await query.edit_message_text(
        "📞 *Связаться с нами:*\n\n"
        "Телефон: +992 [номер телефона]\n"
        "WhatsApp: +992 [номер]\n"
        "Email: info@umed.tj\n\n"
        "🕐 Мы работаем:\n"
        "Пн–Пт: 8:00–18:00\n"
        "Суббота: 9:00–15:00",
        parse_mode="Markdown",
        reply_markup=InlineKeyboardMarkup([
            [InlineKeyboardButton("📱 Позвонить", url="tel:+992XXXXXXXXX")],
            [InlineKeyboardButton("🏠 В главное меню", callback_data="back_main")]
        ])
    )
    return CHOOSING


# ======= ADMIN: загрузка результатов =======
async def admin_upload(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Администратор отправляет: /upload +992901234567"""
    if update.effective_user.id != ADMIN_CHAT_ID:
        await update.message.reply_text("❌ Нет доступа.")
        return

    if not context.args:
        await update.message.reply_text(
            "Использование: /upload +992901234567\n"
            "Затем отправьте PDF файл с результатами."
        )
        return

    phone = context.args[0]
    context.user_data["upload_phone"] = phone
    await update.message.reply_text(
        f"📎 Теперь отправьте PDF файл с результатами для {phone}"
    )


async def receive_document(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Принимает PDF от администратора"""
    if update.effective_user.id != ADMIN_CHAT_ID:
        return

    phone = context.user_data.get("upload_phone")
    if not phone:
        await update.message.reply_text(
            "Сначала используйте /upload +номертелефона"
        )
        return

    file_id = update.message.document.file_id
    if phone not in pending_results:
        pending_results[phone] = []
    pending_results[phone].append(file_id)

    await update.message.reply_text(
        f"✅ Результат сохранён для номера {phone}\n"
        f"Пациент получит файл, когда напишет боту."
    )
    context.user_data["upload_phone"] = None


# ======= НАПОМИНАНИЯ =======
async def send_reminders(context: ContextTypes.DEFAULT_TYPE):
    """Запускается каждый день в 10:00 — отправляет напоминания"""
    tomorrow = (datetime.now() + timedelta(days=1)).strftime("%d.%m.%Y")
    reminded = 0
    for user_id, appt in appointments.items():
        if appt.get("date") == tomorrow:
            try:
                await context.bot.send_message(
                    chat_id=user_id,
                    text=f"⏰ *Напоминание!*\n\n"
                         f"Завтра у вас приём в УМЕД:\n"
                         f"🏥 {appt['service']}\n"
                         f"📅 {appt['date']}\n\n"
                         f"Адрес: г. Душанбе, ул. [Адрес]\n"
                         f"📞 +992 [номер телефона]\n\n"
                         f"Ждём вас! 🙏",
                    parse_mode="Markdown"
                )
                reminded += 1
            except Exception as e:
                logger.error(f"Reminder error for {user_id}: {e}")

    if ADMIN_CHAT_ID and reminded > 0:
        await context.bot.send_message(
            chat_id=ADMIN_CHAT_ID,
            text=f"📊 Напоминания отправлены: {reminded} пациентам на {tomorrow}"
        )


# ======= ЗАПУСК =======
def main():
    app = Application.builder().token(BOT_TOKEN).build()

    conv_handler = ConversationHandler(
        entry_points=[CommandHandler("start", start)],
        states={
            CHOOSING: [
                CallbackQueryHandler(book_appointment, pattern="^book$"),
                CallbackQueryHandler(ask_results, pattern="^results$"),
                CallbackQueryHandler(show_info, pattern="^info$"),
                CallbackQueryHandler(contact, pattern="^contact$"),
                CallbackQueryHandler(main_menu, pattern="^back_main$"),
            ],
            GET_SERVICE: [
                CallbackQueryHandler(select_service, pattern="^service_"),
                CallbackQueryHandler(main_menu, pattern="^back_main$"),
            ],
            GET_NAME: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, get_name)
            ],
            GET_PHONE: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, get_phone)
            ],
            GET_DATE: [
                CallbackQueryHandler(get_date, pattern="^date_"),
                CallbackQueryHandler(main_menu, pattern="^back_main$"),
            ],
            WAITING_RESULT_PHONE: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, check_results),
                CallbackQueryHandler(main_menu, pattern="^back_main$"),
            ],
        },
        fallbacks=[CommandHandler("start", start)],
        allow_reentry=True,
    )

    app.add_handler(conv_handler)
    app.add_handler(CommandHandler("upload", admin_upload))
    app.add_handler(MessageHandler(filters.Document.PDF, receive_document))

    # Напоминания каждый день в 10:00
    app.job_queue.run_daily(
        send_reminders,
        time=datetime.strptime("10:00", "%H:%M").time()
    )

    logger.info("🤖 УМЕД бот запущен!")
    app.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    main()
